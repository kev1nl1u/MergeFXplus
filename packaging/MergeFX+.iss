; Installer di MergeFX+ (Inno Setup 6). Lo costruisce GitHub Actions dopo l'exe (PyInstaller) e il driver audio (driver/):
;   ISCC /DAppVersion=1.2.3 packaging\MergeFX+.iss   ->   dist\installer\MergeFX+-1.2.3-Setup.exe
; Impostazioni e log restano in %APPDATA%\MergeFX+ (non vengono toccati da aggiornamenti e disinstallazione).

#define AppName "MergeFX+"
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

; Il driver lo carica rekordbox, nel suo processo. La cartella ha il nome preso dal contenuto della DLL: un driver nuovo
; va accanto al vecchio e un aggiornamento non tocca mai un file che rekordbox sta usando.
#define DriverId "{93881513-DEF2-4BF4-8587-8D7DB1025985}"
#define DriverSource SourcePath + "..\build\driver\Release\mergefx_asio.dll"
#define DriverTag Copy(GetSHA256OfFile(DriverSource), 1, 8)
#define DriverDll "{app}\driver\" + DriverTag + "\mergefx_asio.dll"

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

[Messages]
FinishedLabel=[name] is installed. In rekordbox, open Preferences > Audio and choose:%n%n      Audio device:  MergeFX+%n      Master Output:  1 / 2%n      Headphones Output:  3 / 4%n%nIf rekordbox is open, close and reopen it first.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; la versione precedente: via i suoi file prima di copiare i nuovi (niente moduli vecchi rimasti)
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\MergeFX+\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#DriverSource}"; DestDir: "{#ExtractFileDir(DriverDll)}"; Flags: ignoreversion uninsrestartdelete; Check: not FileExists(ExpandConstant('{#DriverDll}'))

[Registry]
; l'elenco dei driver ASIO di Windows, dove guarda rekordbox, e la DLL da caricare
Root: HKLM; Subkey: "SOFTWARE\ASIO\{#AppName}"; ValueType: string; ValueName: "CLSID"; ValueData: "{{#DriverId}"; Flags: uninsdeletekey
Root: HKLM; Subkey: "SOFTWARE\ASIO\{#AppName}"; ValueType: string; ValueName: "Description"; ValueData: "{#AppName}"
Root: HKLM; Subkey: "SOFTWARE\Classes\CLSID\{{#DriverId}"; ValueType: string; ValueData: "{#AppName}"; Flags: uninsdeletekey
Root: HKLM; Subkey: "SOFTWARE\Classes\CLSID\{{#DriverId}\InprocServer32"; ValueType: string; ValueData: "{#DriverDll}"
Root: HKLM; Subkey: "SOFTWARE\Classes\CLSID\{{#DriverId}\InprocServer32"; ValueType: string; ValueName: "ThreadingModel"; ValueData: "Both"

[Icons]
Name: "{autoprograms}\MergeFX+"; Filename: "{app}\MergeFX+.exe"
Name: "{autodesktop}\MergeFX+"; Filename: "{app}\MergeFX+.exe"; Tasks: desktopicon

[Run]
; installazione normale: casella "Apri MergeFX+"; aggiornamento dal programma (/SILENT): lo riapre da solo
Filename: "{app}\MergeFX+.exe"; Description: "{cm:LaunchProgram,MergeFX+}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\MergeFX+.exe"; Flags: nowait runasoriginaluser skipifnotsilent

[Code]
// Via i driver delle versioni precedenti. Quello che rekordbox ha ancora caricato resta, fino al prossimo aggiornamento.
procedure CurStepChanged(CurStep: TSetupStep);
var
  Dir: String;
  Found: TFindRec;
begin
  if CurStep <> ssPostInstall then
    Exit;
  Dir := ExpandConstant('{app}\driver\');
  if FindFirst(Dir + '*', Found) then
    try
      repeat
        if (Found.Name <> '.') and (Found.Name <> '..') and (Found.Name <> '{#DriverTag}') then
          DelTree(Dir + Found.Name, True, True, True);
      until not FindNext(Found);
    finally
      FindClose(Found);
    end;
end;
