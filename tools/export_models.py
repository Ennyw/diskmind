"""Convert Mise's two models to ONNX for the Windows app, and prove they still sort the same way.

    pip install -r tools/requirements-convert.txt
    python tools/export_models.py build/models

Writes clip_visual.onnx (CLIP ViT-B/32 image encoder), minilm.onnx (all-MiniLM-L6-v2 with mean pooling),
minilm_tokenizer.json and labels.npz (the category questions, already embedded, so the app needs no CLIP
text encoder), plus report.json. Each model is quantized to 8 bits only if, on a mixed set of test images
and documents, it picks the same category as the original PyTorch model; otherwise it stays 32-bit.
"""
import json
import os
import shutil
import sys

os.environ["MISE_BACKEND"] = "torch"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import numpy as np  # noqa: E402
import torch  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

from mise import ai  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
AGREE, COSINE = 0.95, 0.98          # what an 8-bit model must reach to be shipped


class Visual(torch.nn.Module):
    def __init__(self, clip):
        super().__init__()
        self.clip = clip

    def forward(self, pixel_values):
        e = self.clip.get_image_features(pixel_values=pixel_values)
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
    torch.onnx.export(Visual(tm.clip), (torch.zeros(1, 3, 224, 224),), os.path.join(out, "clip_visual.fp32.onnx"),
                      input_names=["pixel_values"], output_names=["embeds"], opset_version=17,
                      dynamic_axes={"pixel_values": {0: "batch"}, "embeds": {0: "batch"}})
    print("exporting MiniLM")
    ids = torch.tensor([tm.tok(TEST_TEXTS[0])["input_ids"]])
    torch.onnx.export(Sentence(tm.lm), (ids, torch.ones_like(ids), torch.zeros_like(ids)), os.path.join(out, "minilm.fp32.onnx"),
                      input_names=["input_ids", "attention_mask", "token_type_ids"], output_names=["embeds"], opset_version=17,
                      dynamic_axes={n: {0: "batch", 1: "tokens"} for n in ("input_ids", "attention_mask", "token_type_ids")}
                      | {"embeds": {0: "batch"}})
    tm.tok.backend_tokenizer.save(os.path.join(out, "minilm_tokenizer.json"))
    np.savez(os.path.join(out, "labels.npz"), prompts=np.array(ai.prompts_hash()),
             image_cats=np.array(tm.image_cats), cat_emb=tm.cat_emb.astype(np.float32), subj_emb=tm.subj_emb.astype(np.float32),
             doc_cats=np.array(tm.doc_cats), doc_emb=tm.doc_emb.astype(np.float32))

    from onnxruntime.quantization import QuantType, quantize_dynamic
    for name in ("clip_visual", "minilm"):
        quantize_dynamic(os.path.join(out, f"{name}.fp32.onnx"), os.path.join(out, f"{name}.int8.onnx"),
                         weight_type=QuantType.QInt8, op_types_to_quantize=["MatMul", "Gemm"])   # convolutions have no 8-bit CPU kernel

    images, texts = test_images(), TEST_TEXTS
    ref_img = tm.images(images)
    ref_txt = np.stack([tm.text(t) for t in texts])
    ref_icat = (ref_img @ tm.cat_emb.T).argmax(1)
    ref_tcat = (ref_txt @ tm.doc_emb.T).argmax(1)

    def measure(variant):
        for name in ("clip_visual", "minilm"):
            shutil.copy(os.path.join(out, f"{name}.{variant}.onnx"), os.path.join(out, f"{name}.onnx"))
        os.environ["MISE_MODELS"] = out
        try:
            om = ai.OnnxModels()
        except Exception as e:                      # a variant that won't load is simply not shipped
            return {"error": str(e)[:300], "image_agree": 0, "image_cosine": 0, "doc_agree": 0, "doc_cosine": 0}
        img = om.images(images)
        txt = np.stack([om.text(t) for t in texts])
        print(variant, "image cosine", np.round((img * ref_img).sum(1), 4).tolist())
        print(variant, "doc cosine", np.round((txt * ref_txt).sum(1), 4).tolist())
        return {
            "image_agree": float(((img @ om.cat_emb.T).argmax(1) == ref_icat).mean()),
            "image_cosine": float((img * ref_img).sum(1).min()),
            "doc_agree": float(((txt @ om.doc_emb.T).argmax(1) == ref_tcat).mean()),
            "doc_cosine": float((txt * ref_txt).sum(1).min()),
        }

    # where would a document difference come from: the tokens, or the model?
    import onnxruntime as ort
    from tokenizers import Tokenizer
    sess = ort.InferenceSession(os.path.join(out, "minilm.fp32.onnx"), providers=["CPUExecutionProvider"])
    tk = Tokenizer.from_file(os.path.join(out, "minilm_tokenizer.json")); tk.enable_truncation(256); tk.no_padding()
    b = tm.tok([texts[0]], truncation=True, max_length=256, return_tensors="pt")
    e = tk.encode(texts[0])
    print("same tokens:", e.ids == b["input_ids"][0].tolist(), e.type_ids == b["token_type_ids"][0].tolist())
    print("onnx inputs:", [(i.name, i.shape) for i in sess.get_inputs()])
    o = sess.run(None, {k: b[k].numpy() for k in ("input_ids", "attention_mask", "token_type_ids")})[0][0]
    with torch.no_grad():
        w = Sentence(tm.lm)(b["input_ids"], b["attention_mask"], b["token_type_ids"])[0].numpy()
        raw = tm.lm(**b).last_hidden_state.mean(1)[0]
    print("onnx vs wrapper:", float(o @ w), " wrapper vs reference:", float(w @ ref_txt[0]),
          " raw mean vs reference:", float(torch.nn.functional.normalize(raw, dim=0).numpy() @ ref_txt[0]))

    report = {"test_images": len(images), "test_documents": len(texts), "fp32": measure("fp32"), "int8": measure("int8")}
    q = report["int8"]
    pick = {"clip_visual": "int8" if q["image_agree"] >= AGREE and q["image_cosine"] >= COSINE else "fp32",
            "minilm": "int8" if q["doc_agree"] >= AGREE and q["doc_cosine"] >= COSINE else "fp32"}
    report["shipped"] = pick
    for name, variant in pick.items():
        shutil.copy(os.path.join(out, f"{name}.{variant}.onnx"), os.path.join(out, f"{name}.onnx"))
    for f in os.listdir(out):
        if f.endswith((".fp32.onnx", ".int8.onnx")) or f.endswith(".onnx.data"):
            os.remove(os.path.join(out, f))
    report["sizes_mb"] = {f: round(os.path.getsize(os.path.join(out, f)) / 1e6, 1) for f in sorted(os.listdir(out))}
    with open(os.path.join(out, "report.json"), "w") as f:
        json.dump(report, f, indent=1)
    print(json.dumps(report, indent=1))
    f32 = report["fp32"]
    if f32["image_agree"] < AGREE or f32["doc_agree"] < AGREE or f32["image_cosine"] < .99 or f32["doc_cosine"] < .99:
        sys.exit("the converted 32-bit models disagree with PyTorch: something is wrong with the conversion")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "build/models")
