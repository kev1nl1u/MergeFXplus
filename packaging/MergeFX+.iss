; Installer di MergeFX+ (Inno Setup 6). Lo costruisce GitHub Actions dopo PyInstaller:
;   ISCC /DAppVersion=1.2.3 packaging\MergeFX+.iss   ->   dist\installer\MergeFX+-1.2.3-Setup.exe
; Impostazioni e log restano in %APPDATA%\MergeFX+ (non vengono toccati da aggiornamenti e disinstallazione).

#define AppName "MergeFX+"
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{8C4E5B1A-3F2D-4B7E-9A61-2D5C7E0F4A13}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=kev1nl1u
AppPublisherURL=https://github.com/kev1nl1u/MergeFXplus
AppSupportURL=https://github.com/kev1nl1u/MergeFXplus/issues
AppUpdatesURL=https://github.com/kev1nl1u/MergeFXplus/releases
DefaultDirName={autopf}\MergeFX+
DisableProgramGroupPage=yes
OutputDir=..\dist\installer
OutputBaseFilename=MergeFX+-{#AppVersion}-Setup
SetupIconFile=MergeFX+.ico
UninstallDisplayIcon={app}\MergeFX+.exe
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.22000
PrivilegesRequired=admin
CloseApplications=yes
RestartApplications=no
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "renamecable"; Description: "Show the VB-CABLE output as ""MergeFX+"" in rekordbox (renames ""CABLE In 16ch"" in Windows)"; GroupDescription: "rekordbox"

[InstallDelete]
; la versione precedente: via i suoi file prima di copiare i nuovi (niente moduli vecchi rimasti)
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\MergeFX+\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "rename_cable.ps1"; DestDir: "{app}\tools"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\MergeFX+"; Filename: "{app}\MergeFX+.exe"
Name: "{autodesktop}\MergeFX+"; Filename: "{app}\MergeFX+.exe"; Tasks: desktopicon

[Run]
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\tools\rename_cable.ps1"""; Flags: runhidden waituntilterminated; Tasks: renamecable
; installazione normale: casella "Apri MergeFX+"; aggiornamento dal programma (/SILENT): lo riapre da solo
Filename: "{app}\MergeFX+.exe"; Description: "{cm:LaunchProgram,MergeFX+}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\MergeFX+.exe"; Flags: nowait skipifnotsilent

[Code]
function VBCableInstalled: Boolean;
var
  Code: Integer;
begin
  Result := Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    '-NoProfile -Command "if (Get-CimInstance Win32_SoundDevice | Where-Object { $_.Name -like ''*VB-Audio*Cable*'' }) { exit 0 } else { exit 1 }"',
    '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
begin
  if (CurStep = ssPostInstall) and (not WizardSilent) and (not VBCableInstalled) then
    if MsgBox('MergeFX+ needs VB-CABLE, the free virtual audio cable by VB-Audio, to receive rekordbox''s audio.' + #13#10#13#10 +
              'Open its download page now? Unzip it, run VBCABLE_Setup_x64.exe as administrator, click "Install Driver" and restart Windows.' + #13#10#13#10 +
              'Then in rekordbox, Preferences > Audio: output CABLE In 16ch (or MergeFX+), Master Output 1/2, Headphones Output 3/4.',
              mbConfirmation, MB_YESNO) = IDYES then
      ShellExec('open', 'https://vb-audio.com/Cable/', '', '', SW_SHOWNORMAL, ewNoWait, Code);
end;
