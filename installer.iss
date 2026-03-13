; Inno Setup script for Lidl Tracker

[Setup]
AppId={{A1B2C3D4-E5F6-7890-ABCD-EF1234567890}
AppName=Lidl Tracker
AppVersion=1.0.0
AppPublisher=Lidl Tracker
AppPublisherURL=https://github.com/ArtyP/lidl-tracker
DefaultDirName={localappdata}\LidlTracker
DefaultGroupName=Lidl Tracker
PrivilegesRequired=lowest
OutputDir=installer_output
OutputBaseFilename=LidlTrackerSetup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=assets\icon.ico
UninstallDisplayIcon={app}\ReceiptTracker.exe

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "german"; MessagesFile: "compiler:Languages\German.isl"
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "dist\ReceiptTracker\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Lidl Tracker"; Filename: "{app}\ReceiptTracker.exe"
Name: "{group}\{cm:UninstallProgram,Lidl Tracker}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Lidl Tracker"; Filename: "{app}\ReceiptTracker.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ReceiptTracker.exe"; Description: "{cm:LaunchProgram,Lidl Tracker}"; Flags: nowait postinstall skipifsilent
