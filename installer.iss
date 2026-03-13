; Inno Setup script for Receipt Tracker

[Setup]
AppId={{A1B2C3D4-E5F6-7890-ABCD-EF1234567890}
AppName=Receipt Tracker
AppVersion=1.0.0
AppPublisher=Receipt Tracker
AppPublisherURL=https://github.com/user/receipt-tracker
DefaultDirName={localappdata}\ReceiptTracker
DefaultGroupName=Receipt Tracker
PrivilegesRequired=lowest
OutputDir=installer_output
OutputBaseFilename=ReceiptTrackerSetup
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
Name: "{group}\Receipt Tracker"; Filename: "{app}\ReceiptTracker.exe"
Name: "{group}\{cm:UninstallProgram,Receipt Tracker}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Receipt Tracker"; Filename: "{app}\ReceiptTracker.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ReceiptTracker.exe"; Description: "{cm:LaunchProgram,Receipt Tracker}"; Flags: nowait postinstall skipifsilent
