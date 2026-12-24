"""Convert DiskMind's two models to ONNX for the Windows app, and prove they still sort the same way.

    pip install -r tools/requirements-convert.txt
    python tools/export_models.py build/models

Writes clip_visual.onnx (CLIP ViT-B/32 image encoder), clip_text.onnx and clip_tokenizer.json (its text
encoder, so Find can search pictures by what's in them), minilm.onnx (all-MiniLM-L6-v2 with mean pooling),
minilm_tokenizer.json and labels.npz (the category questions, already embedded), plus report.json. Each model is quantized to 8 bits only if, on a mixed set of test images
and documents, it picks the same category as the original PyTorch model. Otherwise only its stored weights
are made smaller, at 8 bits or failing that 16, and widened back to 32 when the app loads it, so it runs at the
same speed. If even that changed an answer, it would stay 32-bit.
"""
import json
import os
import shutil
import sys

os.environ["DISKMIND_BACKEND"] = "torch"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import numpy as np  # noqa: E402
import torch  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

from diskmind import ai  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
AGREE, COSINE = 0.95, 0.98          # what an 8-bit model must reach to be shipped
SMALL_AGREE, SMALL_COSINE = 1.0, 0.995  # storing weights in fewer bits must change no answer at all


def store_small(src, dst, bits):
    """Save a model with its large weights stored at 16 or 8 bits, followed by the steps that widen them back to 32.
    ONNX Runtime does those once, while loading, so the maths and the speed are those of the 32-bit model.
    At 8 bits every 16 weights of a layer share a scale (in a lookup table, every row does), the one with the least
    error. Small and unusual weights stay at 16 bits: they take little room and matter most."""
    import onnx
    from onnx import TensorProto, helper, numpy_helper
    model = onnx.load(src)
    graph = model.graph
    used_by = {}
    for node in graph.node:
        for name in node.input:
            used_by.setdefault(name, node.op_type)
    weights, widen = [], []
    for t in graph.initializer:
        full = numpy_helper.to_array(t) if t.data_type == TensorProto.FLOAT else None
        if full is None or full.size < 1024 or np.abs(full).max() > np.finfo(np.float16).max:
            weights.append(t)
            continue
        table = used_by.get(t.name) == "Gather"
        if bits == 16 or full.ndim != 2 or full.size < 4096 or not (table or used_by.get(t.name) == "MatMul" and full.shape[0] % 16 == 0):
            weights.append(numpy_helper.from_array(full.astype(np.float16), t.name + "_16"))
            widen.append(helper.make_node("Cast", [t.name + "_16"], [t.name], name=t.name + "_widen", to=TensorProto.FLOAT))
            continue
        groups, axis = (full, 1) if table else (full.reshape(-1, 16, full.shape[1]), 1)
        top = np.abs(groups).max(axis=axis, keepdims=True) / 127
        top[top == 0] = 1
        scale, least = top, np.full(top.shape, np.inf)
        for f in np.linspace(.7, 1, 16):            # clipping a rare outlier often lowers the error overall
            off = ((np.clip(np.round(groups / (top * f)), -127, 127) * (top * f) - groups) ** 2).sum(axis=axis, keepdims=True)
            scale, least = np.where(off < least, top * f, scale), np.minimum(off, least)
        small = np.clip(np.round(groups / scale), -127, 127).astype(np.int8)
        n = t.name
        weights += [numpy_helper.from_array(small, n + "_8"), numpy_helper.from_array(scale.astype(np.float16), n + "_scale"),
                    numpy_helper.from_array(np.array(full.shape, np.int64), n + "_shape")]
        widen += [helper.make_node("Cast", [n + "_8"], [n + "_a"], name=n + "_widen", to=TensorProto.FLOAT),
                  helper.make_node("Cast", [n + "_scale"], [n + "_b"], name=n + "_widen_scale", to=TensorProto.FLOAT),
                  helper.make_node("Mul", [n + "_a", n + "_b"], [n + "_c"], name=n + "_rescale"),
                  helper.make_node("Reshape", [n + "_c", n + "_shape"], [n], name=n + "_regroup")]
    nodes = widen + list(graph.node)
    del graph.initializer[:], graph.node[:]
    graph.initializer.extend(weights)
    graph.node.extend(nodes)
    onnx.save(model, dst)


class Visual(torch.nn.Module):
    def __init__(self, clip):
        super().__init__()
        self.clip = clip

    def forward(self, pixel_values):
        e = self.clip.get_image_features(pixel_values=pixel_values)
        e = getattr(e, "pooler_output", e)
        return e / e.norm(dim=-1, keepdim=True)


class ClipText(torch.nn.Module):
    def __init__(self, clip):
        super().__init__()
        self.clip = clip

    def forward(self, input_ids, attention_mask):
        e = self.clip.get_text_features(input_ids=input_ids, attention_mask=attention_mask)
        e = getattr(e, "pooler_output", e)
        return e / e.norm(dim=-1, keepdim=True)


class Sentence(torch.nn.Module):
    def __init__(self, lm):
        super().__init__()
        self.lm = lm

    def forward(self, input_ids, attention_mask, token_type_ids):
        h = self.lm(input_ids=input_ids, attention_mask=attention_mask, token_type_ids=token_type_ids).last_hidden_state
        mask = attention_mask.unsqueeze(-1).to(h.dtype)
        e = (h * mask).sum(1) / mask.sum(1)
        return e / e.norm(dim=-1, keepdim=True)


def test_images():
    """a spread of the kinds of picture people keep in Downloads; made here, so nothing private is involved"""
    rnd = np.random.default_rng(7)
    out = []
    for name in ("flow", "drawers", "tidy"):                        # real app screenshots
        im = Image.open(os.path.join(ROOT, "docs", f"{name}.jpg")).convert("RGB")
        w, h = im.size
        out += [im, im.crop((0, 0, w // 2, h // 2)), im.crop((w // 3, h // 3, w, h))]
    for i in range(6):                                              # pages of text
        im = Image.new("RGB", (850, 1100), "white"); d = ImageDraw.Draw(im)
        d.text((60, 50), f"INVOICE {1000 + i}" if i % 2 else "Meeting notes", fill="black", font_size=40)
        for r in range(28):
            d.text((60, 130 + r * 32), " ".join("lorem ipsum dolor sit amet total 12.50".split()[: 3 + (r * 7 + i) % 6]),
                   fill=(40, 40, 40), font_size=22)
        out.append(im)
    for i in range(6):                                              # pictures with a caption on top
        base = rnd.integers(0, 255, (24, 32, 3), dtype=np.uint8)
        im = Image.fromarray(base).resize((800, 600), Image.BICUBIC).filter(ImageFilter.GaussianBlur(6))
        d = ImageDraw.Draw(im)
        d.text((400, 40), "WHEN THE CODE WORKS", fill="white", font_size=56, anchor="mt", stroke_width=4, stroke_fill="black")
        d.text((400, 560), "FIRST TIME", fill="white", font_size=56, anchor="mb", stroke_width=4, stroke_fill="black")
        out.append(im)
    for i in range(6):                                              # simple marks on plain backgrounds
        im = Image.new("RGB", (512, 512), "white"); d = ImageDraw.Draw(im)
        c = tuple(int(x) for x in rnd.integers(0, 200, 3))
        [d.ellipse, d.rectangle, d.regular_polygon][i % 3](*(((96, 96, 416, 416),) if i % 3 < 2 else ((256, 256, 170), 6)), fill=c)
        d.text((256, 470), "ACME", fill=c, font_size=40, anchor="mm")
        out.append(im)
    for i in range(6):                                              # soft photographic-looking scenes
        base = rnd.integers(0, 255, (6, 8, 3), dtype=np.uint8)
        out.append(Image.fromarray(base).resize((960, 720), Image.BICUBIC).filter(ImageFilter.GaussianBlur(20)))
    return out


SEARCHES = [                        # things people type into Find, to check the text encoder still means the same
    "a cat", "my dog on the sofa", "red car at the beach", "screenshot of a website", "a meme", "company logo",
    "invoice", "a page of text", "sunset over the sea", "birthday party", "a chart", "pixel art character",
    "a selfie", "food on a plate", "mountains with snow", "a receipt", "a poster for a concert", "abstract pattern",
    "a man in a suit", "two people laughing", "a city at night", "game screenshot", "a handwritten note", "a cartoon",
]

TEST_TEXTS = [
    "Invoice number 4471. Item: wireless headphones, quantity 1, price 79.99. Subtotal 79.99, VAT 16.00, total due 95.99.",
    "Curriculum vitae. Experience: barista 2021 to 2023, shift lead. Skills: customer service, cash handling. References on request.",
    "Your train ticket. Departs 08:14 platform 3, arrives 10:02. Seat C24, coach C. Booking reference QX7PL.",
    "Statement of account. Opening balance 1,240.10. Card payments, direct debits, closing balance 980.55. Sort code and account number.",
    "Essay: discuss the causes of the First World War with reference to the alliance system. Word count 1500. Due Friday.",
    "Dear tenant, this letter confirms the terms of your tenancy agreement, which begins on the first of next month. Please sign.",
    "Installation guide. Step 1: unplug the device. Step 2: remove the back cover. Step 3: insert the batteries as shown.",
    "To do: buy milk, call mum, fix bike light, book dentist, reply to Sam about Saturday.",
    "Whitepaper: a decentralised protocol for token staking rewards. Tokenomics, roadmap, team and governance model.",
    "INT. KITCHEN - NIGHT. ALEX opens the fridge. It is empty. ALEX: We need to talk about the milk.",
    "Order confirmation. Thank you for your purchase. Order 99812, two items, paid by card, total 34.50 including delivery.",
    "Lecture notes week 4: supply and demand, elasticity, price controls and the effect of taxes on markets.",
]


def main(out):
    os.makedirs(out, exist_ok=True)
    tm = ai.TorchModels()                      # downloads the original models from Hugging Face the first time
    from transformers import AutoModel, CLIPModel
    # plain attention exports cleanly at any length; it computes the same thing as the fast path
    tm.clip = CLIPModel.from_pretrained(ai.CLIP_ID, attn_implementation="eager").float().eval()
    tm.lm = AutoModel.from_pretrained(ai.TEXT_ID, attn_implementation="eager").float().eval()
    tm.dev = "cpu"
    print("exporting the CLIP image encoder")
    torch.onnx.export(Visual(tm.clip).eval(), (torch.zeros(1, 3, 224, 224),), os.path.join(out, "clip_visual.fp32.onnx"),
                      input_names=["pixel_values"], output_names=["embeds"], opset_version=17,
                      dynamic_axes={"pixel_values": {0: "batch"}, "embeds": {0: "batch"}})
    print("exporting the CLIP text encoder")
    ct = tm.proc.tokenizer(SEARCHES[2], return_tensors="pt")
    torch.onnx.export(ClipText(tm.clip).eval(), (ct["input_ids"], ct["attention_mask"]), os.path.join(out, "clip_text.fp32.onnx"),
                      input_names=["input_ids", "attention_mask"], output_names=["embeds"], opset_version=17,
                      dynamic_axes={"input_ids": {0: "batch", 1: "tokens"}, "attention_mask": {0: "batch", 1: "tokens"},
                                    "embeds": {0: "batch"}})
    tm.proc.tokenizer.backend_tokenizer.save(os.path.join(out, "clip_tokenizer.json"))
    print("exporting MiniLM")
    ids = torch.tensor([tm.tok(TEST_TEXTS[0])["input_ids"]])
    torch.onnx.export(Sentence(tm.lm).eval(), (ids, torch.ones_like(ids), torch.zeros_like(ids)), os.path.join(out, "minilm.fp32.onnx"),
                      input_names=["input_ids", "attention_mask", "token_type_ids"], output_names=["embeds"], opset_version=17,
                      dynamic_axes={n: {0: "batch", 1: "tokens"} for n in ("input_ids", "attention_mask", "token_type_ids")}
                      | {"embeds": {0: "batch"}})
    # export puts each wrapper back in the mode it found it in: make sure that's eval, so dropout stays off
    tm.clip.eval(); tm.lm.eval()
    tm.tok.backend_tokenizer.save(os.path.join(out, "minilm_tokenizer.json"))
    np.savez(os.path.join(out, "labels.npz"), prompts=np.array(ai.prompts_hash()),
             image_cats=np.array(tm.image_cats), cat_emb=tm.cat_emb.astype(np.float32), subj_emb=tm.subj_emb.astype(np.float32),
             doc_cats=np.array(tm.doc_cats), doc_emb=tm.doc_emb.astype(np.float32))

    from onnxruntime.quantization import QuantType, quantize_dynamic
    for name in ("clip_visual", "clip_text", "minilm"):
        quantize_dynamic(os.path.join(out, f"{name}.fp32.onnx"), os.path.join(out, f"{name}.int8.onnx"),
                         weight_type=QuantType.QInt8, op_types_to_quantize=["MatMul", "Gemm"])   # convolutions have no 8-bit CPU kernel

        for bits in (16, 8):
            store_small(os.path.join(out, f"{name}.fp32.onnx"), os.path.join(out, f"{name}.stored{bits}.onnx"), bits)

    images, texts = test_images(), TEST_TEXTS
    ref_img = tm.images(images)
    ref_txt = np.stack([tm.text(t) for t in texts])
    ref_icat = (ref_img @ tm.cat_emb.T).argmax(1)
    ref_tcat = (ref_txt @ tm.doc_emb.T).argmax(1)
    tm.clip.eval()
    ref_q = tm.clip_text(SEARCHES)
    ref_qbest = (ref_q @ ref_img.T).argmax(1)            # the test picture each search would put first

    def measure(variant):
        for name in ("clip_visual", "clip_text", "minilm"):
            shutil.copy(os.path.join(out, f"{name}.{variant}.onnx"), os.path.join(out, f"{name}.onnx"))
        os.environ["DISKMIND_MODELS"] = out
        try:
            om = ai.OnnxModels()
        except Exception as e:                      # a variant that won't load is simply not shipped
            return {"error": str(e)[:300], "image_agree": 0, "image_cosine": 0, "doc_agree": 0, "doc_cosine": 0,
                    "search_agree": 0, "search_cosine": 0}
        if om.ctxt is None:
            return {"error": "the CLIP text encoder didn't load", "image_agree": 0, "image_cosine": 0, "doc_agree": 0,
                    "doc_cosine": 0, "search_agree": 0, "search_cosine": 0}
        img = om.images(images)
        txt = np.stack([om.text(t) for t in texts])
        q = om.clip_text(SEARCHES)
        print(variant, "search cosine", np.round((q * ref_q).sum(1), 4).tolist())
        print(variant, "image cosine", np.round((img * ref_img).sum(1), 4).tolist())
        print(variant, "doc cosine", np.round((txt * ref_txt).sum(1), 4).tolist())
        return {
            "image_agree": float(((img @ om.cat_emb.T).argmax(1) == ref_icat).mean()),
            "image_cosine": float((img * ref_img).sum(1).min()),
            "doc_agree": float(((txt @ om.doc_emb.T).argmax(1) == ref_tcat).mean()),
            "doc_cosine": float((txt * ref_txt).sum(1).min()),
            "search_agree": float(((q @ ref_img.T).argmax(1) == ref_qbest).mean()),
            "search_cosine": float((q * ref_q).sum(1).min()),
        }

    report = {"test_images": len(images), "test_documents": len(texts), "fp32": measure("fp32"), "stored16": measure("stored16"),
              "stored8": measure("stored8"), "int8": measure("int8")}

    def choose(kind):
        for variant, agree, cosine in (("int8", AGREE, COSINE), ("stored8", SMALL_AGREE, SMALL_COSINE),
                                        ("stored16", SMALL_AGREE, SMALL_COSINE)):   # smallest first
            if report[variant][f"{kind}_agree"] >= agree and report[variant][f"{kind}_cosine"] >= cosine:
                return variant
        return "fp32"

    pick = {"clip_visual": choose("image"), "minilm": choose("doc"), "clip_text": choose("search")}
    report["shipped"] = pick
    for name, variant in pick.items():
        shutil.copy(os.path.join(out, f"{name}.{variant}.onnx"), os.path.join(out, f"{name}.onnx"))
    for f in os.listdir(out):
        if f.endswith((".fp32.onnx", ".stored16.onnx", ".stored8.onnx", ".int8.onnx")) or f.endswith(".onnx.data"):
            os.remove(os.path.join(out, f))
    report["sizes_mb"] = {f: round(os.path.getsize(os.path.join(out, f)) / 1e6, 1) for f in sorted(os.listdir(out))}
    with open(os.path.join(out, "report.json"), "w") as f:
        json.dump(report, f, indent=1)
    print(json.dumps(report, indent=1))
    f32 = report["fp32"]
    if (f32["image_agree"] < AGREE or f32["doc_agree"] < AGREE or f32["search_agree"] < AGREE
            or min(f32["image_cosine"], f32["doc_cosine"], f32["search_cosine"]) < .99):
        sys.exit("the converted 32-bit models disagree with PyTorch: something is wrong with the conversion")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "build/models")
