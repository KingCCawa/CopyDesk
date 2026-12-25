[Setup]
AppId=io.github.kingccawa.copydesk
AppName=CopyDesk
AppVersion={#BuildVersion}
DefaultDirName={localappdata}\Programs\CopyDesk
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
WizardStyle=modern
SetupIconFile=..\build\desktop\icon.ico
UninstallDisplayIcon={app}\CopyDesk.exe
OutputDir=..\dist\installers
OutputBaseFilename=CopyDesk-Windows-x64-Setup
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=no

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"

[Files]
Source: "..\dist\CopyDesk\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\CopyDesk"; Filename: "{app}\CopyDesk.exe"
Name: "{userdesktop}\CopyDesk"; Filename: "{app}\CopyDesk.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\CopyDesk.exe"; Description: "{cm:LaunchProgram,CopyDesk}"; Flags: nowait postinstall skipifsilent
