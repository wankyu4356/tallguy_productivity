; 더벨 News Clipper — the installer, also run by the app to update itself.
;
;   ISCC /DAppVersion=1.2.3 /DAppFolder=<what PyInstaller made> clipper.iss       (build_exe.py does this)
;
; Program files are TheBellNewsClipper.exe and _internal\. Everything the app
; writes (.env, state\, archive\, ...) lies beside them and is left alone here,
; unless the person uninstalling says it can go. The old program files are set
; aside before the new ones come in, and put back if anything goes wrong.
;
; Switches of our own:
;   /UPDATE=1        the app started this (app/utils/updater.py) and is closing.
;                    No questions; it is started again afterwards, new or old.
;   /OLDCOPY=folder  a loose executable started this. It is closed, and its folder
;                    written down, so that the app offers to take its settings
;                    over (app/services/older_copy.py).
;
; Keep this file in UTF-8 with a byte order mark.

#ifndef AppVersion
  #error Run build_exe.py, or pass /DAppVersion= and /DAppFolder=
#endif
#define Name "더벨 News Clipper"
#define Exe "TheBellNewsClipper.exe"
; Also in the batch files, which look the installation up by it. Never change it.
#define Id "A4A81F85-3136-4065-A11B-A315E39AA9CD"
; app/utils/instance.py holds this as long as the app runs.
#define Mutex "Local\TheBellNewsClipper.app"
#define Page "https://github.com/wankyu4356/tallguy_productivity"

[Setup]
AppId={{{#Id}}
AppName={#Name}
AppVersion={#AppVersion}
AppVerName={#Name} {#AppVersion}
AppPublisher=News Clipper
AppSupportURL={#Page}
AppUpdatesURL={#Page}/releases
VersionInfoVersion={#AppVersion}
VersionInfoDescription={#Name} 설치
OutputBaseFilename=TheBellNewsClipper_Setup_{#AppVersion}

; For this Windows user only: no administrator needed, and the app may write
; into its own folder.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\TheBellNewsClipper
DisableDirPage=no
AllowNetworkDrive=no
AllowUNCPath=no
DisableWelcomePage=no
DisableProgramGroupPage=yes
DisableReadyPage=yes
UsePreviousTasks=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0

; The app is asked to close in PrepareToInstall below.
CloseApplications=no
RestartIfNeededByRun=no
SetupMutex=Local\TheBellNewsClipper.setup

UninstallDisplayName={#Name}
UninstallDisplayIcon={app}\{#Exe}
SetupIconFile=..\app\static\img\thebell.ico
WizardStyle=modern
WizardImageFile=wizard_*.png
WizardSmallImageFile=badge_*.png
WizardSmallImageBackColor=none
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes

[Languages]
Name: "ko"; MessagesFile: "compiler:Languages\Korean.isl"

[Messages]
WelcomeLabel1=더벨 News Clipper를%n설치할게요
WelcomeLabel2=더벨 기사를 모아 목차와 PDF로 정리해 주는 앱이에요.%n%n관리자 권한은 필요 없어요. 설치할 폴더는 다음 화면에서 고를 수 있어요.%n%n버전 {#AppVersion}
ClickNext=
WizardSelectDir=설치할 폴더
SelectDirDesc=어디에 설치할까요?
SelectDirLabel3=프로그램과 함께 설정, 기록, 만든 보고서가 이 폴더에 저장돼요.
SelectDirBrowseLabel=다른 폴더에 설치하려면 [찾아보기]를 누르세요.
CannotInstallToNetworkDrive=네트워크 드라이브에는 설치할 수 없어요. 자동 클리핑이 시작될 때 드라이브가 연결돼 있지 않을 수 있어요.%n%n이 PC에 있는 드라이브를 골라 주세요.
CannotInstallToUNCPath=네트워크 폴더에는 설치할 수 없어요. 자동 클리핑이 시작될 때 연결돼 있지 않을 수 있어요.%n%n이 PC에 있는 드라이브를 골라 주세요.
DirExistsTitle=이미 있는 폴더예요
DirExists=%1%n%n이미 있는 폴더예요. 여기에 설치할까요? 안에 있는 파일은 그대로 남아요.
WizardSelectTasks=바로 가기와 자동 시작
SelectTasksDesc=필요한 것만 골라 주세요.
SelectTasksLabel2=자동 시작은 나중에 앱의 설정 화면에서도 바꿀 수 있어요.
WizardPreparing=설치 준비
PreparingDesc=켜져 있는 클리퍼를 닫고 있어요.
CannotContinue=문제를 해결한 뒤 [뒤로]를 누르고 다시 진행해 주세요.
WizardInstalling=설치하는 중
InstallingLabel=잠시만 기다려 주세요.
FinishedHeadingLabel=설치를 마쳤어요!
FinishedLabel=이제 시작 메뉴에서 더벨 News Clipper를 찾을 수 있어요.%n%n켜 두면 작업 표시줄 오른쪽 아래(트레이)에 Clawd가 있어요. 전에 쓰던 클리퍼가 있으면 처음 열리는 화면에서 설정을 그대로 가져올 수 있어요.
FinishedLabelNoIcons=켜 두면 작업 표시줄 오른쪽 아래(트레이)에 Clawd가 있어요.
ClickFinish=
ConfirmUninstall=%1를 제거할까요?
UninstallStatusLabel=%1를 제거하고 있어요. 잠시만 기다려 주세요.
UninstalledAll=%1를 제거했어요.
UninstalledMost=%1를 제거했어요.%n%n만들어 둔 보고서처럼 지우지 않은 파일은 설치했던 폴더에 남아 있어요.

[Tasks]
; Only for a new place: an update leaves these as they are.
Name: "desktop"; Description: "바탕 화면에 바로 가기 만들기"; Check: NewPlace
Name: "signin"; Description: "Windows에 로그인하면 트레이에 켜 두기 (매일 자동 클리핑을 쓰면 켜 두세요)"; Check: NewPlace

[Files]
Source: "{#AppFolder}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#Name}"; Filename: "{app}\{#Exe}"; WorkingDir: "{app}"
Name: "{autoprograms}\{#Name} 업데이트"; Filename: "{app}\{#Exe}"; Parameters: "--update"; WorkingDir: "{app}"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\{#Exe}"; WorkingDir: "{app}"; Tasks: desktop

[Registry]
; The same entry the app's own switch writes (app/utils/autostart.py), which
; also takes it away again (--uninstall).
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "TheBellNewsClipper"; ValueData: """{app}\{#Exe}"" --background"; Tasks: signin

[Run]
Filename: "{app}\{#Exe}"; WorkingDir: "{app}"; Description: "{#Name} 열기"; Flags: postinstall nowait skipifsilent

[Code]
const
  NL = #13#10;
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{{#Id}}_is1';

var
  Folder: String;       { where the program goes, once that is settled }
  SetAside: Boolean;    { the old program files wait there as *.old }
  Installed: Boolean;
  Older: String;        { the folder of the copy used until now, if that is another one }
  Purge: Boolean;

function IsUpdate: Boolean;
begin
  Result := ExpandConstant('{param:UPDATE|0}') = '1';
end;

function Same(A, B: String): Boolean;
begin
  Result := CompareText(RemoveBackslashUnlessRoot(A), RemoveBackslashUnlessRoot(B)) = 0;
end;

function InstalledFolder: String;
begin
  if not RegQueryStringValue(HKCU, UninstallKey, 'InstallLocation', Result) then
    Result := '';
end;

function NewPlace: Boolean;
begin
  Result := not Same(InstalledFolder, WizardDirValue);
end;

{ --- the app, if it runs ------------------------------------------------------- }

function IsOpen: Boolean;
begin
  Result := CheckForMutexes('{#Mutex}');
end;

function ClosedWithin(Seconds: Integer): Boolean;
var
  I: Integer;
begin
  for I := 1 to Seconds * 4 do begin
    if not IsOpen then break;
    Sleep(250);
  end;
  Result := not IsOpen;
end;

{ Every running TheBellNewsClipper.exe: its process number, a space, its path. }
function Copies: TArrayOfString;
var
  Service, Found, Item: Variant;
  I, N: Integer;
begin
  N := 0;
  SetArrayLength(Result, 0);
  try
    Service := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Service.ConnectServer('.', 'root\CIMV2');
    Found := Service.ExecQuery('SELECT ProcessId, ExecutablePath FROM Win32_Process WHERE Name = "{#Exe}"');
    for I := 0 to Found.Count - 1 do begin
      Item := Found.ItemIndex(I);
      if not VarIsNull(Item.ExecutablePath) then begin
        N := N + 1;
        SetArrayLength(Result, N);
        Result[N - 1] := IntToStr(Item.ProcessId) + ' ' + Item.ExecutablePath;
        Log('Running: ' + Result[N - 1]);
      end;
    end;
  except
    Log('Cannot list the running programs: ' + GetExceptionMessage);
  end;
end;

function PathOf(Copy1: String): String;
begin
  Result := Copy(Copy1, Pos(' ', Copy1) + 1, Length(Copy1));
end;

{ Versions before 1.0 have no version number, and don't know --quit. }
function Knows(Path: String): Boolean;
var
  Version: String;
begin
  Result := GetVersionNumbersString(Path, Version) and (Version <> '0.0.0.0');
end;

procedure Kill(Running: TArrayOfString; Which: String);
var
  I, Code: Integer;
begin
  for I := 0 to GetArrayLength(Running) - 1 do
    if (Which = '') or Same(PathOf(Running[I]), Which) then
      { /T: with the browser it drives }
      Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /PID ' + Copy(Running[I], 1, Pos(' ', Running[I]) - 1),
        '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

{ Whether the copy at that path says it is in the middle of a clipping. Any
  other answer shows in whether it closes. }
function RefusesToClose(Path: String): Boolean;
var
  Code: Integer;
begin
  Result := False;
  if IsOpen and Knows(Path) then
    Result := Exec(Path, '--quit', ExtractFileDir(Path), SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 2);
end;

{ '' once no copy of the app is open any more, else what to tell the user. }
function CloseApp: String;
var
  Running: TArrayOfString;
  Question: String;
  Busy: Boolean;
  I: Integer;
begin
  Result := '';
  if IsUpdate then
    ClosedWithin(30);
  Running := Copies;
  for I := 0 to GetArrayLength(Running) - 1 do
    if not Same(ExtractFileDir(PathOf(Running[I])), WizardDirValue) then
      Older := ExtractFileDir(PathOf(Running[I]));
  if not IsOpen then exit;

  Question := '더벨 News Clipper가 켜져 있어요.' + NL + '닫고 계속할까요?';
  for I := 0 to GetArrayLength(Running) - 1 do
    if not Knows(PathOf(Running[I])) then begin
      Question := Question + NL + NL + '지금 하고 있는 클리핑이 있으면 끊겨요.';
      break;
    end;
  if SuppressibleMsgBox(Question, mbConfirmation, MB_OKCANCEL, IDOK) <> IDOK then begin
    Result := '클리퍼를 닫아야 설치할 수 있어요.';
    exit;
  end;

  Busy := False;
  for I := 0 to GetArrayLength(Running) - 1 do
    Busy := Busy or RefusesToClose(PathOf(Running[I]));
  if GetArrayLength(Running) = 0 then
    { Windows would not say where it runs: ask at the places known. }
    Busy := RefusesToClose(WizardDirValue + '\{#Exe}') or RefusesToClose(InstalledFolder + '\{#Exe}')
      or RefusesToClose(ExpandConstant('{param:OLDCOPY|}') + '\{#Exe}');
  if Busy then begin
    Result := '지금 클리핑을 하고 있어서 닫지 않았어요. 끝난 다음에 다시 해 주세요.';
    exit;
  end;
  if not ClosedWithin(2) then
    Kill(Running, '');
  while not ClosedWithin(5) do
    { None of these: a copy running from its source code. }
    if SuppressibleMsgBox('클리퍼가 아직 켜져 있어요.' + NL + NL +
        '트레이(작업 표시줄 오른쪽 아래)의 Clawd 아이콘을 오른쪽 클릭해 [종료]한 뒤 [다시 시도]를 눌러 주세요.',
        mbError, MB_RETRYCANCEL, IDCANCEL) <> IDRETRY then begin
      Result := '클리퍼를 닫아야 설치할 수 있어요.';
      exit;
    end;
end;

{ --- the program files ------------------------------------------------------------ }

procedure PutBack;
begin
  if not SetAside then exit;
  Log('Putting the old program files back');
  if DirExists(Folder + '\_internal.old') then begin
    DelTree(Folder + '\_internal', True, True, True);
    RenameFile(Folder + '\_internal.old', Folder + '\_internal');
  end;
  if FileExists(Folder + '\{#Exe}.old') then begin
    DeleteFile(Folder + '\{#Exe}');
    RenameFile(Folder + '\{#Exe}.old', Folder + '\{#Exe}');
  end;
  SetAside := False;
end;

procedure Sweep;
begin
  DelTree(Folder + '\_internal.del', True, True, True);
  DeleteFile(Folder + '\{#Exe}.del');
end;

{ Out of the way, but there to go back to. '' when that worked. Renaming also
  shows whether anything still uses them: Windows then refuses. }
function MoveOldFiles: String;
var
  I: Integer;
  Running: TArrayOfString;
begin
  Result := '';
  Sweep;
  if DirExists(Folder + '\_internal.old') or FileExists(Folder + '\{#Exe}.old') then begin
    { An installation was cut off here. What it left is incomplete; what it
      had set aside is not. }
    DelTree(Folder + '\_internal', True, True, True);
    DeleteFile(Folder + '\{#Exe}');
    SetAside := True;
    exit;
  end;
  for I := 1 to 40 do begin
    if not DirExists(Folder + '\_internal') or
       RenameFile(Folder + '\_internal', Folder + '\_internal.old') then begin
      SetAside := True;
      if not FileExists(Folder + '\{#Exe}') or
         RenameFile(Folder + '\{#Exe}', Folder + '\{#Exe}.old') then exit;
    end;
    Sleep(500);
  end;
  PutBack;
  Result := '다른 프로그램이 클리퍼 폴더의 파일을 쓰고 있어요. 그 폴더를 열어 둔 창을 닫고 다시 해 주세요.' +
    NL + NL + Folder;
  Running := Copies;
  for I := 0 to GetArrayLength(Running) - 1 do
    if Same(ExtractFileDir(PathOf(Running[I])), Folder) then
      Result := '지금 자동 클리핑을 하고 있어요. 끝난 다음에(보통 15분 안쪽) 다시 해 주세요.';
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Folder := RemoveBackslashUnlessRoot(ExpandConstant('{app}'));
  Result := CloseApp;
  if Result = '' then
    Result := MoveOldFiles;
end;

{ For the app's first page: where the settings used until now are. }
procedure NoteOlderCopy;
var
  Line: TArrayOfString;
begin
  if Older = '' then Older := ExpandConstant('{param:OLDCOPY|}');
  if (Older = '') and not Same(InstalledFolder, Folder) then Older := InstalledFolder;
  if (Older = '') or Same(Older, Folder) then exit;
  ForceDirectories(Folder + '\state');
  SetArrayLength(Line, 1);
  Line[0] := RemoveBackslashUnlessRoot(Older);
  SaveStringsToUTF8FileWithoutBOM(Folder + '\state\older_copy.txt', Line, False);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
    NoteOlderCopy       { before this installation is the registered one }
  else if CurStep = ssPostInstall then begin
    Installed := True;
    SetAside := False;
    { Two steps, because *.old means "go back to this one". }
    RenameFile(Folder + '\_internal.old', Folder + '\_internal.del');
    RenameFile(Folder + '\{#Exe}.old', Folder + '\{#Exe}.del');
    Sweep;
  end;
end;

procedure DeinitializeSetup;
var
  Code: Integer;
begin
  if not Installed then
    PutBack;
  if IsUpdate then begin
    if Folder = '' then
      Folder := RemoveBackslashUnlessRoot(ExpandConstant('{param:DIR|}'));
    Exec(Folder + '\{#Exe}', '--background', Folder, SW_SHOWNORMAL, ewNoWait, Code);
  end;
end;

{ --- the pages ------------------------------------------------------------------------ }

function Inside(Path, Parent: String): Boolean;
begin
  Result := Pos(Lowercase(AddBackslash(Parent)), Lowercase(AddBackslash(Path))) = 1;
end;

{ '' when the app can live there. }
function WrongPlace(Path: String): String;
var
  Existing, Probe: String;
begin
  Result := '';
  if Inside(Path, ExpandConstant('{commonpf}')) or Inside(Path, ExpandConstant('{commonpf32}'))
     or Inside(Path, ExpandConstant('{win}')) then begin
    Result := 'Windows가 지키는 폴더라서 앱이 설정과 기록을 저장할 수 없어요. 다른 폴더를 골라 주세요.';
    exit;
  end;
  if DirExists(Path + '\_internal') and not FileExists(Path + '\{#Exe}')
     and not FileExists(Path + '\{#Exe}.old') then begin
    Result := '이 폴더에는 다른 프로그램이 있어요. 새 폴더를 골라 주세요.';
    exit;
  end;
  Existing := Path;
  while not DirExists(Existing) and (ExtractFileDir(Existing) <> Existing) do
    Existing := ExtractFileDir(Existing);
  Probe := AddBackslash(Existing) + '~clipper-setup';
  if CreateDir(Probe) then
    RemoveDir(Probe)
  else
    Result := '이 폴더에는 파일을 만들 수 없어요. 다른 폴더를 골라 주세요.';
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Problem: String;
begin
  Result := True;
  if (CurPageID <> wpSelectDir) or IsUpdate then exit;
  Problem := WrongPlace(RemoveBackslashUnlessRoot(WizardDirValue));
  if Problem <> '' then begin
    SuppressibleMsgBox(Problem, mbError, MB_OK, IDOK);
    Result := False;
  end else if (Pos('\onedrive', Lowercase(WizardDirValue)) > 0) and NewPlace then
    Result := SuppressibleMsgBox('OneDrive 안에 있는 폴더예요. 브라우저 파일처럼 계속 바뀌는 것까지 동기화돼서 ' +
      '느려지거나 충돌이 날 수 있어요.' + NL + NL + '그래도 여기에 설치할까요?',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDYES) = IDYES;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  { The last page before the work starts: which one that is depends on
    whether the page with the tasks has anything on it. }
  if (CurPageID = wpSelectTasks) or ((CurPageID = wpSelectDir) and not NewPlace) then
    WizardForm.NextButton.Caption := SetupMessage(msgButtonInstall)
  else if CurPageID = wpFinished then
    WizardForm.NextButton.Caption := SetupMessage(msgButtonFinish)
  else
    WizardForm.NextButton.Caption := SetupMessage(msgButtonNext);
end;

{ --- uninstalling --------------------------------------------------------------------------- }

function IsThisOpen(Path: String): Boolean;
var
  Running: TArrayOfString;
  I: Integer;
begin
  Running := Copies;
  { None where one is open: Windows would not say. Then it may well be this one. }
  Result := (GetArrayLength(Running) = 0) and IsOpen;
  for I := 0 to GetArrayLength(Running) - 1 do
    Result := Result or Same(PathOf(Running[I]), Path);
end;

procedure CloseThis(Path: String);
begin
  if not IsThisOpen(Path) then exit;
  if SuppressibleMsgBox('더벨 News Clipper가 켜져 있어요.' + NL + '닫고 계속할까요?',
                        mbConfirmation, MB_OKCANCEL, IDOK) <> IDOK then
    Abort;
  if RefusesToClose(Path) then begin
    SuppressibleMsgBox('지금 클리핑을 하고 있어요. 끝난 다음에 다시 해 주세요.', mbError, MB_OK, IDOK);
    Abort;
  end;
  ClosedWithin(2);
  Kill(Copies, Path);
end;

{ Out of a folder whose name the person may have used as well, only what is ours. }
procedure Clear(Path, Ours: String);
begin
  DelTree(Path + '\' + Ours, False, True, False);
  RemoveDir(Path);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Code: Integer;
  Root, Extra: String;
begin
  Root := ExpandConstant('{app}');
  if CurUninstallStep = usAppMutexCheck then
    CloseThis(Root + '\{#Exe}')       { after "remove it?", before anything is }
  else if CurUninstallStep = usUninstall then begin
    { A folder with the source code in it is not ours alone. }
    if not FileExists(Root + '\launcher.py') then
      Purge := SuppressibleMsgBox('설정과 기록도 지울까요?' + NL + NL +
        '[예] 더벨 계정, Claude 키, 관심 목록, 전달 기록을 지워요. 되돌릴 수 없어요.' + NL +
        '[아니요] 남겨 둬요. 다시 설치하면 이어서 쓸 수 있어요.' + NL + NL +
        '만들어 둔 보고서(archive, output 폴더)는 어느 쪽이든 지우지 않아요.',
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES;
    { The daily tasks, the start with Windows, the saved keys: only the app
      knows which of them are its own (app/utils/farewell.py). }
    Extra := '';
    if Purge then Extra := ' --purge';
    Exec(Root + '\{#Exe}', '--uninstall' + Extra, Root, SW_HIDE, ewWaitUntilTerminated, Code);
  end else if CurUninstallStep = usPostUninstall then begin
    Folder := Root;
    Sweep;
    if Purge then begin
      DeleteFile(Root + '\.env');
      DelTree(Root + '\state', True, True, True);
      DelTree(Root + '\eval', True, True, True);
      Clear(Root + '\logs', '*.log');
      Clear(Root + '\fonts', 'AnthropicSerif-*.ttf');
      DelTree(Root + '\browser_profile', True, True, True);
      DelTree(Root + '\browser_profile_auto', True, True, True);
      RemoveDir(Root + '\archive');       { these two only when empty }
      RemoveDir(Root + '\output');
    end;
    RemoveDir(Root);
  end;
end;
