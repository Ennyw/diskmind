; Inno Setup script for Mise-Setup.exe. Built by .github/workflows/release.yml:
;   ISCC.exe /DAppVersion=1.0.0 packaging\mise.iss
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{8C3F5E2A-6B1D-4E7A-9F21-5D0C3A7B9E14}
AppName=Mise
AppVersion={#AppVersion}
AppVerName=Mise {#AppVersion}
AppPublisher=Mise
AppPublisherURL=https://github.com/Ennyw/mise
AppSupportURL=https://github.com/Ennyw/mise/issues
DefaultDirName={localappdata}\Programs\Mise
DefaultGroupName=Mise
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=commandline
OutputDir=..\dist
OutputBaseFilename=Mise-Setup
SetupIconFile=..\mise\web\icon.ico
UninstallDisplayIcon={app}\Mise.exe
UninstallDisplayName=Mise
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Add Mise to the Desktop"; Flags: unchecked

[Files]
Source: "..\dist\Mise\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Mise"; Filename: "{app}\Mise.exe"; Comment: "Every file in its place"
Name: "{autodesktop}\Mise"; Filename: "{app}\Mise.exe"; Comment: "Every file in its place"; Tasks: desktopicon

[Run]
Filename: "{app}\Mise.exe"; Description: "Open Mise"; Flags: nowait postinstall skipifsilent

; Your settings, history and what Mise has learned (in %USERPROFILE%\.mise) are kept on uninstall,
; so a reinstall carries on where you left off and every past tidy can still be undone.
