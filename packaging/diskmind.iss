; Inno Setup script for DiskMind-Setup.exe. Built by .github/workflows/release.yml:
;   ISCC.exe /DAppVersion=1.0.0 packaging\diskmind.iss
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{8C3F5E2A-6B1D-4E7A-9F21-5D0C3A7B9E14}
AppName=DiskMind
AppVersion={#AppVersion}
AppVerName=DiskMind {#AppVersion}
AppPublisher=DiskMind
AppPublisherURL=https://github.com/Ennyw/diskmind
AppSupportURL=https://github.com/Ennyw/diskmind/issues
DefaultDirName={localappdata}\Programs\DiskMind
; DiskMind used to be called Mise. The AppId above is unchanged, so this installs as an upgrade over Mise;
; it goes in the new folder, and the old one is cleared below.
UsePreviousAppDir=no
DefaultGroupName=DiskMind
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=commandline
OutputDir=..\dist
OutputBaseFilename=DiskMind-Setup
SetupIconFile=..\diskmind\web\icon.ico
UninstallDisplayIcon={app}\DiskMind.exe
UninstallDisplayName=DiskMind
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
; drawn from the app icon by make_wizard_images.py; Setup picks the size that suits the screen
WizardImageFile=wizard-side-100.bmp,wizard-side-150.bmp,wizard-side-200.bmp,wizard-side-250.bmp
WizardSmallImageFile=wizard-corner-100.bmp,wizard-corner-150.bmp,wizard-corner-200.bmp,wizard-corner-250.bmp
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[InstallDelete]
; The copy installed under the old name, and its shortcuts. Only Mise's own install folder: settings,
; history and what it learned are in %USERPROFILE% and are moved, not deleted, on first start.
Type: filesandordirs; Name: "{localappdata}\Programs\Mise"
Type: files; Name: "{autoprograms}\Mise.lnk"
Type: files; Name: "{autodesktop}\Mise.lnk"
Type: files; Name: "{userprograms}\Mise.lnk"

[Tasks]
Name: "desktopicon"; Description: "Add DiskMind to the Desktop"

[Files]
Source: "..\dist\DiskMind\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\DiskMind"; Filename: "{app}\DiskMind.exe"; Comment: "Every file in its place"
Name: "{autodesktop}\DiskMind"; Filename: "{app}\DiskMind.exe"; Comment: "Every file in its place"; Tasks: desktopicon

[Run]
Filename: "{app}\DiskMind.exe"; Description: "Open DiskMind"; Flags: nowait postinstall skipifsilent

; Your settings, history and what DiskMind has learned (in %USERPROFILE%\.diskmind) are kept on uninstall,
; so a reinstall carries on where you left off and every past tidy can still be undone.

[Code]
// Close the running app before its files are replaced: the copy installed under the old name (Mise.exe) and
// its window, an Edge app window whose profile lives in ~/.mise\window (or ~/.diskmind\window). Left open,
// that window keeps ~/.mise in use, so the first start can't move it to ~/.diskmind. Nothing is lost: the
// app saves as it goes. The PowerShell, encoded so no quoting can break it, stops only Edge processes
// started with one of those two profiles:
//   Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" | Where-Object { $_.CommandLine -match '\\\.(mise|diskmind)\\window' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM Mise.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM DiskMind.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    '-NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand RwBlAHQALQBDAGkAbQBJAG4AcwB0AGEAbgBjAGUAIABXAGkAbgAzADIAXwBQAHIAbwBjAGUAcwBzACAALQBGAGkAbAB0AGUAcgAgACIATgBhAG0AZQA9ACcAbQBzAGUAZABnAGUALgBlAHgAZQAnACIAIAB8ACAAVwBoAGUAcgBlAC0ATwBiAGoAZQBjAHQAIAB7ACAAJABfAC4AQwBvAG0AbQBhAG4AZABMAGkAbgBlACAALQBtAGEAdABjAGgAIAAnAFwAXABcAC4AKABtAGkAcwBlAHwAZABpAHMAawBtAGkAbgBkACkAXABcAHcAaQBuAGQAbwB3ACcAIAB9ACAAfAAgAEYAbwByAEUAYQBjAGgALQBPAGIAagBlAGMAdAAgAHsAIABTAHQAbwBwAC0AUAByAG8AYwBlAHMAcwAgAC0ASQBkACAAJABfAC4AUAByAG8AYwBlAHMAcwBJAGQAIAAtAEYAbwByAGMAZQAgAC0ARQByAHIAbwByAEEAYwB0AGkAbwBuACAAUwBpAGwAZQBuAHQAbAB5AEMAbwBuAHQAaQBuAHUAZQAgAH0A', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Result := '';
end;
