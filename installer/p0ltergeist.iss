; Inno Setup script for P0ltergeist-Setup.exe. Built by .github/workflows/build-windows.yml after PyInstaller.

#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif

[Setup]
; keep this AppId the same forever: it's how a new setup file knows to upgrade the old install
AppId={{5D0C7B1E-93A4-4E57-8B6F-2C41F7A90D38}
AppName=P0ltergeist
AppVersion={#MyAppVersion}
AppVerName=P0ltergeist {#MyAppVersion}
AppPublisher=ShamanShade
AppPublisherURL=https://github.com/ShamanShade/P0ltergeist
PrivilegesRequired=lowest
DefaultDirName={autopf}\P0ltergeist
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=P0ltergeist-Setup
SetupIconFile=..\icon.ico
UninstallDisplayIcon={app}\P0ltergeist.exe
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"

[InstallDelete]
; clear out libraries from an older version before copying the new ones
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\P0ltergeist\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\P0ltergeist"; Filename: "{app}\P0ltergeist.exe"; AppUserModelID: "ShamanShade.P0ltergeist"
Name: "{autodesktop}\P0ltergeist"; Filename: "{app}\P0ltergeist.exe"; AppUserModelID: "ShamanShade.P0ltergeist"; Tasks: desktopicon

[Registry]
; "Start P0ltergeist when Windows starts" is turned on in the app; uninstalling clears it
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "P0ltergeist"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\P0ltergeist.exe"; Description: "Start P0ltergeist now"; Flags: nowait postinstall skipifsilent
; after an update started from inside P0ltergeist (setup run with /relaunch=1), open it again
Filename: "{app}\P0ltergeist.exe"; Flags: nowait; Check: Relaunch

[Code]
function Relaunch: Boolean;
begin
  Result := ExpandConstant('{param:relaunch|0}') = '1';
end;
