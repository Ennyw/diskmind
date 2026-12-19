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
Name: "desktopicon"; Description: "Add DiskMind to the Desktop"; Flags: unchecked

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
// Close the copy installed under the old name (Mise.exe) before its folder is cleared, as Setup would
// for DiskMind.exe itself. Nothing is lost: it saves as it goes.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM Mise.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Result := '';
end;
