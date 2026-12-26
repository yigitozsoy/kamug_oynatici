; kamug (tamga ailesi) — Inno Setup 6 kurulum betiği
; Uygulamanın eski adı gamma (3.0.x'e kadar). AppId aynı kaldığı için eski kurulumun üstüne kurulur;
; eski klasör, kısayollar ve kayıtlar temizlenir (aşağıda [InstallDelete], [Registry] deletekey, [Code]).
; Doğrudan değil, packaging\build.ps1 üzerinden derleyin (önce PyInstaller çıktısı ve extensions.iss gerekir).

#include "version.iss"
#define AppName "kamug"
#define AppExe "kamug.exe"

[Setup]
AppId={{6F1C2B8E-4A7D-4E2B-9C61-0A9D3E5B7C21}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=tamga
DefaultDirName={autopf}\{#AppName}
; Eski gamma klasörüne değil, yeni klasöre kurulsun (eskisi [Code]'da silinir)
UsePreviousAppDir=no
DirExistsWarning=no
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableReadyPage=yes
DisableFinishedPage=yes
PrivilegesRequired=lowest
; Dosya tarihleri UTC saklansın. Varsayılan "yerel saat": GitHub'da (UTC) derlenen kurulum Türkiye'de tarihleri
; 3 saat kaydırıyordu; VLC eklenti önbelleği (plugins.dat) tarih tutmayınca geçersiz sayılıyor, libvlc_new 339
; eklentiyi tek tek açıyordu (Defender taramasıyla ~15 sn açılış). Yerel derlemede de doğru çalışır.
TimeStampsInUTC=yes
; kamug-export komutu için PATH değişince açık pencerelere haber verilsin
ChangesEnvironment=yes
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\build\installer
OutputBaseFilename=kamug-setup-{#AppVersion}
SetupIconFile=..\kamug\assets\logo.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
; Lisans sayfası yok: GPL kabul gerektirmez (kullanmak için onay istemez); LICENSE.txt kurulum klasörüne konur.
Compression=lzma2/ultra64
SolidCompression=yes
; Görünüm (Inno Setup 6.7+): Windows 11 stili, Windows'un açık/koyu temasını izler, ayırıcı çizgiler yok.
; Renkler kamug'un temalarıyla aynı (koyu: YouTube siyahı, açık: beyaz); görseller make_meta.py'de üretilir.
WizardStyle=modern dynamic windows11 hidebevels
WizardSizePercent=115,108
WizardBackColor=#ffffff
WizardBackColorDynamicDark=#0f0f0f
WizardImageBackColor=#ffffff
WizardImageBackColorDynamicDark=#0f0f0f
WizardSmallImageBackColor=#ffffff
WizardSmallImageBackColorDynamicDark=#0f0f0f
WizardSmallImageFile={#WizSmall}
WizardSmallImageFileDynamicDark={#WizSmallDark}
WizardImageFile={#WizLarge}
WizardImageFileDynamicDark={#WizLargeDark}
ChangesAssociations=yes
CloseApplications=yes
; Yalnızca çalışan .exe'ler kapatılsın. KamugThumbs.dll Gezgin'in içinde yüklü olduğundan varsayılan filtre
; (*.exe,*.dll,*.chm) Gezgin'i kapatmayı öneriyordu; kapatınca masaüstü ve görev çubuğu gidiyor.
; Kilitli DLL'i [Code] içinde kenara alıyoruz (MoveAsideThumbDll).
CloseApplicationsFilter=*.exe
RestartApplications=no

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
turkish.TypeModel=3D model
english.TypeModel=3D model
turkish.TypeImage=Görsel
english.TypeImage=Image
turkish.TypeAudio=Ses
english.TypeAudio=Audio
turkish.TypeVideo=Video
english.TypeVideo=Video
turkish.ShellGroup=Windows entegrasyonu:
english.ShellGroup=Windows integration:
turkish.TaskContext=Sağ tık menüsüne "Open with kamug" ekle (medya dosyaları ve klasörler)
english.TaskContext=Add "Open with kamug" to the right-click menu (media files and folders)
turkish.OpenWith=Open with kamug
english.OpenWith=Open with kamug
turkish.Desc=Video, müzik, görsel ve 3D modelleri açan evrensel medya oynatıcı
english.Desc=Universal media player for video, music, images and 3D models
turkish.SetupTitle=Kurulum seçenekleri
english.SetupTitle=Setup options
turkish.SetupDesc=Kurulum profilini seç veya kategorileri ve özellikleri tek ekrandan özelleştir.
english.SetupDesc=Pick a preset or customize file categories and features on one screen.
turkish.PresetBasic=Basit (Medya)
english.PresetBasic=Simple (Media)
turkish.PresetFull=Kapsamlı (Hepsi)
english.PresetFull=Full (All)
turkish.PresetAI=Kapsamlı + Yapay Zekâ
english.PresetAI=Full + AI Tools
turkish.SecTypes=Dosya türleri
english.SecTypes=File types
turkish.SecOpts=Özellikler ve entegrasyon
english.SecOpts=Features & integration
turkish.SecAI=Yapay zekâ & web (ilk kullanımda iner)
english.SecAI=AI & web (downloaded on first use)
turkish.CatVideo=Video  (.mp4, .mkv, .avi…)
english.CatVideo=Video  (.mp4, .mkv, .avi…)
turkish.CatAudio=Müzik & Ses  (.mp3, .flac, .wav…)
english.CatAudio=Music & Audio  (.mp3, .flac, .wav…)
turkish.CatImage=Görsel & RAW  (.jpg, .png, .svg…)
english.CatImage=Images & RAW  (.jpg, .png, .svg…)
turkish.CatModel=3B Modeller  (.stl, .obj, .glb, .3mf…)
english.CatModel=3D Models  (.stl, .obj, .glb, .3mf…)
turkish.CatStep=STEP / IGES (CAD, ~85 MB)
english.CatStep=STEP / IGES (CAD, ~85 MB)
turkish.CatDoc=Belgeler & Kod  (.pdf, .docx, .xlsx…)
english.CatDoc=Docs & Code  (.pdf, .docx, .xlsx…)
turkish.CatArchive=Arşivler  (.zip, .7z, .rar, .tar…)
english.CatArchive=Archives  (.zip, .7z, .rar, .tar…)
turkish.OptDesktop=Masaüstü kısayolu
english.OptDesktop=Desktop shortcut
turkish.OptContext=Sağ tık: "Open with kamug"
english.OptContext=Right-click: "Open with kamug"
turkish.OptCli=Komut satırı (kamug-export)
english.OptCli=Command line (kamug-export)
turkish.OptOcr=Transkript & OCR (metin / formül)
english.OptOcr=Transcript & OCR (text / formulas)
turkish.OptYt=Linkten indir / izle (YouTube vb.)
english.OptYt=Download / stream links (YouTube…)
turkish.InstallingClean=kamug kuruluyor…
english.InstallingClean=Installing kamug…
turkish.TypeDoc=Belge
english.TypeDoc=Document
turkish.RunDefaults=Varsayılan uygulama ayarını aç (seçtiğin türler için "Varsayılan olarak ayarla"ya bas)
english.RunDefaults=Open default app settings (press "Set default" for the selected types)

[Files]
Source: "..\build\dist\kamug\*"; DestDir: "{app}"; Excludes: "\step\*"; Flags: ignoreversion recursesubdirs createallsubdirs
; İsteğe bağlı STEP / IGES motoru
Source: "..\build\dist\kamug\step\*"; DestDir: "{app}\step"; Check: SelStep; Flags: ignoreversion recursesubdirs createallsubdirs skipifsourcedoesntexist

[InstallDelete]
; Önceki sürümün Python/Qt dosyaları: üstüne kurunca eskileri kalıyordu (python313 + python314, iki numpy...)
Type: filesandordirs; Name: "{app}\_internal"
; Güncellemede STEP desteğinden vazgeçildiyse eski motoru kaldır
Type: filesandordirs; Name: "{app}\step"; Check: not SelStep
; Eski ad (gamma): Başlat menüsü klasörü (iki kapsamda da) ve masaüstü kısayolu (yenileri kamug adıyla oluşur)
Type: filesandordirs; Name: "{autoprograms}\gamma"
Type: filesandordirs; Name: "{userprograms}\gamma"
Type: files; Name: "{autodesktop}\gamma.lnk"
Type: files; Name: "{userdesktop}\gamma.lnk"

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Check: SelDesktop

[Registry]
; Uygulama kaydı ("Birlikte aç" listesi ve Varsayılan uygulamalar ayarı)
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExe}"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "{#AppName}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExe}\shell\open\command"; ValueType: string; ValueData: """{app}\{#AppExe}"" ""%1"""
Root: HKA; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\{#AppExe}"; ValueType: string; ValueData: "{app}\{#AppExe}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\kamug"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\kamug\Capabilities"; ValueType: string; ValueName: "ApplicationName"; ValueData: "{#AppName}"
Root: HKA; Subkey: "Software\kamug\Capabilities"; ValueType: string; ValueName: "ApplicationDescription"; ValueData: "{cm:Desc}"
Root: HKA; Subkey: "Software\RegisteredApplications"; ValueType: string; ValueName: "kamug"; ValueData: "Software\kamug\Capabilities"; Flags: uninsdeletevalue
; "Arka planda hazır beklet" açıldıysa uygulama Windows açılış kaydını kendisi yazar; kaldırırken silinsin
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "kamug"; Flags: dontcreatekey uninsdeletevalue

; Eski ad (gamma) kayıtları kaldırılır; "Birlikte aç" ve Varsayılan uygulamalar'da iki ayrı uygulama görünmesin
Root: HKA; Subkey: "Software\gamma"; Flags: deletekey
Root: HKA; Subkey: "Software\RegisteredApplications"; ValueName: "gamma"; Flags: deletevalue
Root: HKA; Subkey: "Software\Classes\Applications\gamma.exe"; Flags: deletekey
Root: HKA; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\gamma.exe"; Flags: deletekey
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\video\shell\GammaPlayer"; Flags: deletekey
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\audio\shell\GammaPlayer"; Flags: deletekey
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\image\shell\GammaPlayer"; Flags: deletekey
Root: HKA; Subkey: "Software\Classes\Directory\shell\GammaPlayer"; Flags: deletekey

; ProgID'ler. Adları (gamma.video vb.) eski addan kalır ve bilerek değiştirilmez: Windows'un varsayılan uygulama
; seçimi (UserChoice) bu adlara bağlı; değişirse kullanıcının seçimi boşa düşer, internetten inen dosyalarda uyarı çıkar.
; Görünen tür adı (Gezgin'in Tür sütunu) Windows diliyle: Görsel / Image, Video, Ses / Audio, 3D model; yanında uygulama adı yok
; EditFlags = FTA_OpenIsSafe: internetten inen dosyalar (MOTW) açılırken "Güvenlik uyarısı - Bilinmeyen yayımcı" sorulmasın
Root: HKA; Subkey: "Software\Classes\gamma.video"; ValueType: string; ValueData: "{cm:TypeVideo}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\gamma.video"; ValueType: dword; ValueName: "EditFlags"; ValueData: "$00010000"
Root: HKA; Subkey: "Software\Classes\gamma.video\DefaultIcon"; ValueType: string; ValueData: "{app}\{#AppExe},0"
Root: HKA; Subkey: "Software\Classes\gamma.video\shell\open\command"; ValueType: string; ValueData: """{app}\{#AppExe}"" ""%1"""
Root: HKA; Subkey: "Software\Classes\gamma.audio"; ValueType: string; ValueData: "{cm:TypeAudio}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\gamma.audio"; ValueType: dword; ValueName: "EditFlags"; ValueData: "$00010000"
Root: HKA; Subkey: "Software\Classes\gamma.audio\DefaultIcon"; ValueType: string; ValueData: "{app}\{#AppExe},0"
Root: HKA; Subkey: "Software\Classes\gamma.audio\shell\open\command"; ValueType: string; ValueData: """{app}\{#AppExe}"" ""%1"""
Root: HKA; Subkey: "Software\Classes\gamma.image"; ValueType: string; ValueData: "{cm:TypeImage}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\gamma.image"; ValueType: dword; ValueName: "EditFlags"; ValueData: "$00010000"
Root: HKA; Subkey: "Software\Classes\gamma.image\DefaultIcon"; ValueType: string; ValueData: "{app}\{#AppExe},0"
Root: HKA; Subkey: "Software\Classes\gamma.image\shell\open\command"; ValueType: string; ValueData: """{app}\{#AppExe}"" ""%1"""
Root: HKA; Subkey: "Software\Classes\gamma.model"; ValueType: string; ValueData: "{cm:TypeModel}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\gamma.model"; ValueType: dword; ValueName: "EditFlags"; ValueData: "$00010000"
Root: HKA; Subkey: "Software\Classes\gamma.model\DefaultIcon"; ValueType: string; ValueData: "{app}\{#AppExe},0"
Root: HKA; Subkey: "Software\Classes\gamma.model\shell\open\command"; ValueType: string; ValueData: """{app}\{#AppExe}"" ""%1"""
Root: HKA; Subkey: "Software\Classes\gamma.doc"; ValueType: string; ValueData: "{cm:TypeDoc}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\gamma.doc"; ValueType: dword; ValueName: "EditFlags"; ValueData: "$00010000"
Root: HKA; Subkey: "Software\Classes\gamma.doc\DefaultIcon"; ValueType: string; ValueData: "{app}\{#AppExe},0"
Root: HKA; Subkey: "Software\Classes\gamma.doc\shell\open\command"; ValueType: string; ValueData: """{app}\{#AppExe}"" ""%1"""

; Sağ tık menüsü (isteğe bağlı)
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\video\shell\Kamug"; ValueType: string; ValueData: "{cm:OpenWith}"; Check: SelContextMenu; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\video\shell\Kamug"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppExe}"; Check: SelContextMenu
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\video\shell\Kamug\command"; ValueType: string; ValueData: """{app}\{#AppExe}"" ""%1"""; Check: SelContextMenu
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\audio\shell\Kamug"; ValueType: string; ValueData: "{cm:OpenWith}"; Check: SelContextMenu; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\audio\shell\Kamug"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppExe}"; Check: SelContextMenu
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\audio\shell\Kamug\command"; ValueType: string; ValueData: """{app}\{#AppExe}"" ""%1"""; Check: SelContextMenu
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\image\shell\Kamug"; ValueType: string; ValueData: "{cm:OpenWith}"; Check: SelContextMenu; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\image\shell\Kamug"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppExe}"; Check: SelContextMenu
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\image\shell\Kamug\command"; ValueType: string; ValueData: """{app}\{#AppExe}"" ""%1"""; Check: SelContextMenu
Root: HKA; Subkey: "Software\Classes\Directory\shell\Kamug"; ValueType: string; ValueData: "{cm:OpenWith}"; Check: SelContextMenu; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\Directory\shell\Kamug"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppExe}"; Check: SelContextMenu
Root: HKA; Subkey: "Software\Classes\Directory\shell\Kamug\command"; ValueType: string; ValueData: """{app}\{#AppExe}"" ""%1"""; Check: SelContextMenu

; Gezgin'de STL / OBJ küçük resimleri (KamugThumbs.dll, .NET COM sunucusu; regasm gerekmez)
Root: HKA; Subkey: "Software\Classes\CLSID\{{7d1c6a52-3f4e-4b8e-9a51-6b0f2a9c4e31}"; ValueType: string; ValueData: "kamug 3D thumbnail provider"; Flags: uninsdeletekey
; Yalıtılmış önizleme işlemi kullanıcı başına COM kayıtlarını görmüyor; Microsoft'un 3MF sağlayıcısı gibi Gezgin içinde çalışır
Root: HKA; Subkey: "Software\Classes\CLSID\{{7d1c6a52-3f4e-4b8e-9a51-6b0f2a9c4e31}"; ValueType: dword; ValueName: "DisableProcessIsolation"; ValueData: 1
Root: HKA; Subkey: "Software\Classes\CLSID\{{7d1c6a52-3f4e-4b8e-9a51-6b0f2a9c4e31}\InprocServer32"; ValueType: string; ValueData: "mscoree.dll"
Root: HKA; Subkey: "Software\Classes\CLSID\{{7d1c6a52-3f4e-4b8e-9a51-6b0f2a9c4e31}\InprocServer32"; ValueType: string; ValueName: "ThreadingModel"; ValueData: "Both"
Root: HKA; Subkey: "Software\Classes\CLSID\{{7d1c6a52-3f4e-4b8e-9a51-6b0f2a9c4e31}\InprocServer32"; ValueType: string; ValueName: "Class"; ValueData: "KamugThumbs.Provider"
Root: HKA; Subkey: "Software\Classes\CLSID\{{7d1c6a52-3f4e-4b8e-9a51-6b0f2a9c4e31}\InprocServer32"; ValueType: string; ValueName: "Assembly"; ValueData: "KamugThumbs, Version=1.0.0.0, Culture=neutral, PublicKeyToken=null"
Root: HKA; Subkey: "Software\Classes\CLSID\{{7d1c6a52-3f4e-4b8e-9a51-6b0f2a9c4e31}\InprocServer32"; ValueType: string; ValueName: "RuntimeVersion"; ValueData: "v4.0.30319"
Root: HKA; Subkey: "Software\Classes\CLSID\{{7d1c6a52-3f4e-4b8e-9a51-6b0f2a9c4e31}\InprocServer32"; ValueType: string; ValueName: "CodeBase"; ValueData: "file:///{app}\KamugThumbs.dll"
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.stl\ShellEx\{{e357fccd-a995-4576-b01f-234630154e96}"; ValueType: string; ValueData: "{{7d1c6a52-3f4e-4b8e-9a51-6b0f2a9c4e31}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.obj\ShellEx\{{e357fccd-a995-4576-b01f-234630154e96}"; ValueType: string; ValueData: "{{7d1c6a52-3f4e-4b8e-9a51-6b0f2a9c4e31}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.glb\ShellEx\{{e357fccd-a995-4576-b01f-234630154e96}"; ValueType: string; ValueData: "{{7d1c6a52-3f4e-4b8e-9a51-6b0f2a9c4e31}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.ply\ShellEx\{{e357fccd-a995-4576-b01f-234630154e96}"; ValueType: string; ValueData: "{{7d1c6a52-3f4e-4b8e-9a51-6b0f2a9c4e31}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.off\ShellEx\{{e357fccd-a995-4576-b01f-234630154e96}"; ValueType: string; ValueData: "{{7d1c6a52-3f4e-4b8e-9a51-6b0f2a9c4e31}"; Flags: uninsdeletekey
; .gltf: harici .bin / doku dosyaları yan klasörden okunsun diye dosya yoluyla çalışan ikinci sınıf
Root: HKA; Subkey: "Software\Classes\CLSID\{{437a1563-8258-4e3c-80de-511965bd614c}"; ValueType: string; ValueData: "kamug glTF thumbnail provider"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\CLSID\{{437a1563-8258-4e3c-80de-511965bd614c}"; ValueType: dword; ValueName: "DisableProcessIsolation"; ValueData: 1
Root: HKA; Subkey: "Software\Classes\CLSID\{{437a1563-8258-4e3c-80de-511965bd614c}\InprocServer32"; ValueType: string; ValueData: "mscoree.dll"
Root: HKA; Subkey: "Software\Classes\CLSID\{{437a1563-8258-4e3c-80de-511965bd614c}\InprocServer32"; ValueType: string; ValueName: "ThreadingModel"; ValueData: "Both"
Root: HKA; Subkey: "Software\Classes\CLSID\{{437a1563-8258-4e3c-80de-511965bd614c}\InprocServer32"; ValueType: string; ValueName: "Class"; ValueData: "KamugThumbs.FileProvider"
Root: HKA; Subkey: "Software\Classes\CLSID\{{437a1563-8258-4e3c-80de-511965bd614c}\InprocServer32"; ValueType: string; ValueName: "Assembly"; ValueData: "KamugThumbs, Version=1.0.0.0, Culture=neutral, PublicKeyToken=null"
Root: HKA; Subkey: "Software\Classes\CLSID\{{437a1563-8258-4e3c-80de-511965bd614c}\InprocServer32"; ValueType: string; ValueName: "RuntimeVersion"; ValueData: "v4.0.30319"
Root: HKA; Subkey: "Software\Classes\CLSID\{{437a1563-8258-4e3c-80de-511965bd614c}\InprocServer32"; ValueType: string; ValueName: "CodeBase"; ValueData: "file:///{app}\KamugThumbs.dll"
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.gltf\ShellEx\{{e357fccd-a995-4576-b01f-234630154e96}"; ValueType: string; ValueData: "{{437a1563-8258-4e3c-80de-511965bd614c}"; Flags: uninsdeletekey

; Uzantı başına "Birlikte aç" kayıtları (make_meta.py üretir)
#include "extensions_registry.iss"

[Run]
; Kurulum bitince bitiş ekranı olmadan doğrudan kamug açılır
Filename: "{app}\{#AppExe}"; Flags: nowait skipifsilent
; Uygulama içi güncelleme (kamug/updater.py) sessiz kurar: bitince kamug kullanıcının kendi yetkisiyle yeniden açılır
Filename: "{app}\{#AppExe}"; Flags: nowait runasoriginaluser; Check: RelaunchAfterUpdate

[Code]
// ---------------------------------------------------------------- uygulama içi güncelleme
// kamug/updater.py kurulumu /SILENT ... /kamugrelaunch=1 ile başlatır.
function RelaunchAfterUpdate(): Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:kamugrelaunch|0}') = '1');
end;

// ---------------------------------------------------------------- Gezgin'in kilitlediği küçük resim DLL'i
// KamugThumbs.dll Gezgin'in içinde çalışır (DisableProcessIsolation), bu yüzden üstüne yazılamaz ve silinemez.
// Ama Windows kullanımdaki bir dosyanın ADININ değiştirilmesine izin verir: eskisini "KamugThumbs.dll.N.old"
// yapıp yenisini yazıyoruz. Gezgin eskisini bellekte kullanmaya devam eder; yeniden başlayınca yenisini yükler.
// Eski kopyalar bir sonraki kurulumda / kaldırmada (artık kilitli değilse) silinir.
procedure DeleteOldThumbDlls;
var
  FR: TFindRec;
  Dir: String;
begin
  Dir := ExpandConstant('{app}\');
  if FindFirst(Dir + 'KamugThumbs.dll.*.old', FR) then
  try
    repeat
      DeleteFile(Dir + FR.Name);   // hâlâ kilitliyse sessizce kalır
    until not FindNext(FR);
  finally
    FindClose(FR);
  end;
end;

procedure MoveAsideThumbDll;
var
  Src, Dst: String;
  i: Integer;
begin
  Src := ExpandConstant('{app}\KamugThumbs.dll');
  DeleteOldThumbDlls;
  if FileExists(Src) and not DeleteFile(Src) then
  begin
    i := 1;
    repeat
      Dst := Src + '.' + IntToStr(i) + '.old';
      i := i + 1;
    until not FileExists(Dst);
    if not RenameFile(Src, Dst) then
      Log('KamugThumbs.dll kenara alınamadı: ' + Src);
  end;
end;

// ---------------------------------------------------------------- eski ad (gamma) klasörü
// AppId aynı, ama yeni sürüm yeni klasöre kurulur (UsePreviousAppDir=no). Önceki kurulumun yeri kurulumdan önce
// okunur; kurulum bitince içinde gamma.exe varsa silinir. Gezgin'in kilitlediği eski küçük resim DLL'i önce
// kenara alınır (silinemezse yeniden başlatmadan sonra bir sonraki kurulumda / elle silinebilir, zararsız).
var
  OldAppDir: String;

function InitializeSetup(): Boolean;
begin
  OldAppDir := '';
  RegQueryStringValue(HKA, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{6F1C2B8E-4A7D-4E2B-9C61-0A9D3E5B7C21}_is1',
    'Inno Setup: App Path', OldAppDir);
  Result := True;
end;

procedure RemoveOldAppDir;
var
  Dll: String;
begin
  if (OldAppDir = '') or (CompareText(RemoveBackslashUnlessRoot(OldAppDir), RemoveBackslashUnlessRoot(ExpandConstant('{app}'))) = 0) then
    Exit;
  if not FileExists(AddBackslash(OldAppDir) + 'gamma.exe') then
    Exit;
  Dll := AddBackslash(OldAppDir) + 'GammaThumbs.dll';
  if FileExists(Dll) and not DeleteFile(Dll) then
    RenameFile(Dll, Dll + '.old');
  if not DelTree(OldAppDir, True, True, True) then
    Log('Eski klasör tamamen silinemedi: ' + OldAppDir);
end;

// ---------------------------------------------------------------- kamug-export: kullanıcı PATH'i
// Kurulum klasörü kullanıcının PATH'ine eklenir (görev seçiliyse), seçilmezse ya da kaldırılınca çıkarılır.
function PathHas(const Path, Dir: String): Boolean;
begin
  Result := Pos(';' + Uppercase(Dir) + ';', ';' + Uppercase(Path) + ';') > 0;
end;

procedure SetUserPath(Add: Boolean);
var
  Path, Dir: String;
  P: Integer;
begin
  Dir := ExpandConstant('{app}');
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', Path) then
    Path := '';
  if Add then
  begin
    if PathHas(Path, Dir) then Exit;
    if (Path <> '') and (Copy(Path, Length(Path), 1) <> ';') then
      Path := Path + ';';
    Path := Path + Dir;
  end else
  begin
    if not PathHas(Path, Dir) then Exit;
    Path := ';' + Path + ';';
    P := Pos(';' + Uppercase(Dir) + ';', Uppercase(Path));
    Delete(Path, P, Length(Dir) + 1);
    Path := Copy(Path, 2, Length(Path) - 2);
  end;
  RegWriteExpandStringValue(HKCU, 'Environment', 'Path', Path);
end;

// ---------------------------------------------------------------- Tek ekran kurulum seçenekleri + sade ilerleme çubuğu
var
  SetupPage: TWizardPage;
  ChkVideo, ChkAudio, ChkImage, ChkModel, ChkStep, ChkDoc, ChkArchive: TNewCheckBox;
  ChkDesktop, ChkContext, ChkCli, ChkOcr, ChkYt: TNewCheckBox;
  PctLabel: TNewStaticText;
  OrigClientH: Integer;
  CompactInstall: Boolean;

function CatSel(Cat: String): Boolean;
begin
  if Cat = 'video' then Result := (ChkVideo = nil) or ChkVideo.Checked
  else if Cat = 'audio' then Result := (ChkAudio = nil) or ChkAudio.Checked
  else if Cat = 'image' then Result := (ChkImage = nil) or ChkImage.Checked
  else if Cat = 'model' then Result := (ChkModel = nil) or ChkModel.Checked
  else if Cat = 'doc' then Result := (ChkDoc <> nil) and ChkDoc.Checked
  else if Cat = 'archive' then Result := (ChkArchive <> nil) and ChkArchive.Checked
  else Result := False;
end;

function AnyAssoc: Boolean;
begin
  Result := CatSel('video') or CatSel('audio') or CatSel('image') or CatSel('model') or CatSel('doc') or CatSel('archive');
end;

function SelDesktop: Boolean;
begin
  Result := (ChkDesktop = nil) or ChkDesktop.Checked;
end;

function SelContextMenu: Boolean;
begin
  Result := (ChkContext = nil) or ChkContext.Checked;
end;

function SelStep: Boolean;
begin
  Result := (ChkModel <> nil) and ChkModel.Checked and (ChkStep <> nil) and ChkStep.Checked;
end;

function SelCli: Boolean;
begin
  Result := (ChkCli = nil) or ChkCli.Checked;
end;

procedure SyncStepEnabled(Sender: TObject);
begin
  if (ChkStep <> nil) and (ChkModel <> nil) then
  begin
    ChkStep.Enabled := ChkModel.Checked;
    if not ChkModel.Checked then
      ChkStep.Checked := False;
  end;
end;

procedure ApplyPresetBasic(Sender: TObject);
begin
  ChkVideo.Checked := True;
  ChkAudio.Checked := True;
  ChkImage.Checked := True;
  ChkModel.Checked := False;
  ChkStep.Checked := False;
  SyncStepEnabled(nil);
  ChkDoc.Checked := False;
  ChkArchive.Checked := False;
  ChkDesktop.Checked := True;
  ChkContext.Checked := True;
  ChkCli.Checked := False;
  ChkOcr.Checked := False;
  ChkYt.Checked := False;
end;

procedure ApplyPresetFull(Sender: TObject);
begin
  ChkVideo.Checked := True;
  ChkAudio.Checked := True;
  ChkImage.Checked := True;
  ChkModel.Checked := True;
  SyncStepEnabled(nil);
  ChkStep.Checked := True;
  ChkDoc.Checked := True;
  ChkArchive.Checked := True;
  ChkDesktop.Checked := True;
  ChkContext.Checked := True;
  ChkCli.Checked := True;
  ChkOcr.Checked := False;
  ChkYt.Checked := False;
end;

procedure ApplyPresetAI(Sender: TObject);
begin
  ApplyPresetFull(nil);
  ChkOcr.Checked := True;
  ChkYt.Checked := True;
end;

function BoolStr(V: Boolean): String;
begin
  if V then Result := 'true' else Result := 'false';
end;

procedure SaveSetupChoices;
var
  Dir, Path, Body: String;
begin
  Dir := ExpandConstant('{localappdata}\kamug');
  ForceDirectories(Dir);
  Path := Dir + '\setup_choices.json';
  Body := '{' + #13#10 +
          '  "transcript_enabled": ' + BoolStr(ChkOcr.Checked) + ',' + #13#10 +
          '  "yt_enabled": ' + BoolStr(ChkYt.Checked) + ',' + #13#10 +
          '  "show_docs": ' + BoolStr(ChkDoc.Checked or ChkArchive.Checked) + #13#10 +
          '}' + #13#10;
  SaveStringToFile(Path, Body, False);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  RC: Integer;
begin
  // Açık kamug.exe varsa soru sormadan sessizce kapat (Preparing to Install sayfası çıkmasın)
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#AppExe}', '', SW_HIDE, ewWaitUntilTerminated, RC);
  Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
    MoveAsideThumbDll;
  if CurStep = ssPostInstall then
  begin
    RemoveOldAppDir;
    SetUserPath(SelCli);
    if not WizardSilent then
      SaveSetupChoices;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    SetUserPath(False);
  if CurUninstallStep = usPostUninstall then
    DeleteOldThumbDlls;
end;

function MakeSectionLabel(Parent: TWinControl; Text: String; X, Y, W: Integer): TNewStaticText;
begin
  Result := TNewStaticText.Create(SetupPage);
  Result.Parent := Parent;
  Result.Caption := Text;
  Result.Left := X;
  Result.Top := Y;
  Result.Width := W;
  Result.Font.Style := [fsBold];
end;

function MakeChk(Parent: TWinControl; Text: String; X, Y, W: Integer; Checked: Boolean): TNewCheckBox;
begin
  Result := TNewCheckBox.Create(SetupPage);
  Result.Parent := Parent;
  Result.Caption := Text;
  Result.Left := X;
  Result.Top := Y;
  Result.Width := W;
  Result.Height := ScaleY(20);
  Result.Checked := Checked;
end;

function PrevBool(Key: String; Def: Boolean): Boolean;
var
  V: String;
begin
  V := GetPreviousData(Key, '');
  if V = '1' then Result := True
  else if V = '0' then Result := False
  else Result := Def;
end;

procedure InitializeWizard;
var
  BBasic, BFull, BAI: TNewButton;
  ColW, RightX, Y, StepY, BtnW: Integer;
begin
  SetupPage := CreateCustomPage(wpSelectDir, CustomMessage('SetupTitle'), CustomMessage('SetupDesc'));

  // Üstte 3 kurulum profili düğmesi: Basit | Kapsamlı | Kapsamlı + Yapay Zekâ
  BtnW := (SetupPage.SurfaceWidth - ScaleX(16)) div 3;
  BBasic := TNewButton.Create(SetupPage);
  BBasic.Parent := SetupPage.Surface;
  BBasic.Caption := CustomMessage('PresetBasic');
  BBasic.Left := 0;
  BBasic.Top := 0;
  BBasic.Width := BtnW;
  BBasic.Height := ScaleY(26);
  BBasic.OnClick := @ApplyPresetBasic;

  BFull := TNewButton.Create(SetupPage);
  BFull.Parent := SetupPage.Surface;
  BFull.Caption := CustomMessage('PresetFull');
  BFull.Left := BtnW + ScaleX(8);
  BFull.Top := 0;
  BFull.Width := BtnW;
  BFull.Height := ScaleY(26);
  BFull.OnClick := @ApplyPresetFull;

  BAI := TNewButton.Create(SetupPage);
  BAI.Parent := SetupPage.Surface;
  BAI.Caption := CustomMessage('PresetAI');
  BAI.Left := (BtnW + ScaleX(8)) * 2;
  BAI.Top := 0;
  BAI.Width := SetupPage.SurfaceWidth - BAI.Left;
  BAI.Height := ScaleY(26);
  BAI.OnClick := @ApplyPresetAI;

  ColW := (SetupPage.SurfaceWidth - ScaleX(14)) div 2;
  RightX := ColW + ScaleX(14);
  StepY := ScaleY(22);

  // Sol sütun: Dosya türleri (kategori kategori) + 3B altında STEP
  Y := ScaleY(36);
  MakeSectionLabel(SetupPage.Surface, CustomMessage('SecTypes'), 0, Y, ColW);
  Y := Y + ScaleY(20);
  ChkVideo := MakeChk(SetupPage.Surface, CustomMessage('CatVideo'), 0, Y, ColW, PrevBool('CatVideo', True));
  Y := Y + StepY;
  ChkAudio := MakeChk(SetupPage.Surface, CustomMessage('CatAudio'), 0, Y, ColW, PrevBool('CatAudio', True));
  Y := Y + StepY;
  ChkImage := MakeChk(SetupPage.Surface, CustomMessage('CatImage'), 0, Y, ColW, PrevBool('CatImage', True));
  Y := Y + StepY;
  ChkModel := MakeChk(SetupPage.Surface, CustomMessage('CatModel'), 0, Y, ColW, PrevBool('CatModel', True));
  ChkModel.OnClick := @SyncStepEnabled;
  Y := Y + StepY;
  ChkStep := MakeChk(SetupPage.Surface, CustomMessage('CatStep'), ScaleX(18), Y, ColW - ScaleX(18), PrevBool('CatStep', True));
  Y := Y + StepY;
  ChkDoc := MakeChk(SetupPage.Surface, CustomMessage('CatDoc'), 0, Y, ColW, PrevBool('CatDoc', False));
  Y := Y + StepY;
  ChkArchive := MakeChk(SetupPage.Surface, CustomMessage('CatArchive'), 0, Y, ColW, PrevBool('CatArchive', False));
  SyncStepEnabled(nil);

  // Sağ sütun: Windows entegrasyonu + Yapay Zekâ / OCR / Linkten indir
  Y := ScaleY(36);
  MakeSectionLabel(SetupPage.Surface, CustomMessage('SecOpts'), RightX, Y, ColW);
  Y := Y + ScaleY(20);
  ChkDesktop := MakeChk(SetupPage.Surface, CustomMessage('OptDesktop'), RightX, Y, ColW, PrevBool('OptDesktop', True));
  Y := Y + StepY;
  ChkContext := MakeChk(SetupPage.Surface, CustomMessage('OptContext'), RightX, Y, ColW, PrevBool('OptContext', True));
  Y := Y + StepY;
  ChkCli := MakeChk(SetupPage.Surface, CustomMessage('OptCli'), RightX, Y, ColW, PrevBool('OptCli', True));
  Y := Y + StepY + ScaleY(10);

  MakeSectionLabel(SetupPage.Surface, CustomMessage('SecAI'), RightX, Y, ColW);
  Y := Y + ScaleY(20);
  ChkOcr := MakeChk(SetupPage.Surface, CustomMessage('OptOcr'), RightX, Y, ColW, PrevBool('OptOcr', False));
  Y := Y + StepY;
  ChkYt := MakeChk(SetupPage.Surface, CustomMessage('OptYt'), RightX, Y, ColW, PrevBool('OptYt', False));

  // Kurulum ekranını sadeleştir: boşluksuz kompakt pencere, kalın tam genişlik bar + üstte yüzde
  OrigClientH := WizardForm.ClientHeight;
  CompactInstall := False;
  WizardForm.FilenameLabel.Visible := False;
  WizardForm.StatusLabel.Visible := False;

  PctLabel := TNewStaticText.Create(WizardForm);
  PctLabel.Parent := WizardForm.InstallingPage;
  PctLabel.Left := 0;
  PctLabel.Top := 0;
  PctLabel.Width := WizardForm.InnerNotebook.Width;
  PctLabel.Font.Style := [fsBold];
  PctLabel.Caption := CustomMessage('InstallingClean') + '  0%';

  WizardForm.ProgressGauge.Left := 0;
  WizardForm.ProgressGauge.Top := ScaleY(24);
  WizardForm.ProgressGauge.Width := WizardForm.InnerNotebook.Width;
  WizardForm.ProgressGauge.Height := ScaleY(26);
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpInstalling then
  begin
    WizardForm.FilenameLabel.Visible := False;
    WizardForm.StatusLabel.Visible := False;
    WizardForm.MainPanel.Visible := False;
    if not CompactInstall then
    begin
      CompactInstall := True;
      WizardForm.ClientHeight := ScaleY(126);
    end;
    WizardForm.OuterNotebook.Height := ScaleY(82);
    WizardForm.InnerNotebook.Top := ScaleY(14);
    WizardForm.InnerNotebook.Height := ScaleY(62);
    PctLabel.Width := WizardForm.InnerNotebook.Width;
    WizardForm.ProgressGauge.Left := 0;
    WizardForm.ProgressGauge.Top := ScaleY(24);
    WizardForm.ProgressGauge.Width := WizardForm.InnerNotebook.Width;
    WizardForm.ProgressGauge.Height := ScaleY(26);
  end else if CompactInstall then
  begin
    CompactInstall := False;
    WizardForm.MainPanel.Visible := True;
    WizardForm.ClientHeight := OrigClientH;
  end;
end;

procedure CurInstallProgressChanged(CurProgress, MaxProgress: Integer);
var
  Pct: Integer;
begin
  if (PctLabel <> nil) and (MaxProgress > 0) then
  begin
    Pct := (CurProgress * 100) div MaxProgress;
    if Pct > 100 then Pct := 100;
    PctLabel.Caption := CustomMessage('InstallingClean') + '  ' + IntToStr(Pct) + '%';
  end;
end;

procedure RegisterPreviousData(PreviousDataKey: Integer);
begin
  if ChkVideo = nil then Exit;
  SetPreviousData(PreviousDataKey, 'CatVideo', IntToStr(Ord(ChkVideo.Checked)));
  SetPreviousData(PreviousDataKey, 'CatAudio', IntToStr(Ord(ChkAudio.Checked)));
  SetPreviousData(PreviousDataKey, 'CatImage', IntToStr(Ord(ChkImage.Checked)));
  SetPreviousData(PreviousDataKey, 'CatModel', IntToStr(Ord(ChkModel.Checked)));
  SetPreviousData(PreviousDataKey, 'CatStep', IntToStr(Ord(ChkStep.Checked)));
  SetPreviousData(PreviousDataKey, 'CatDoc', IntToStr(Ord(ChkDoc.Checked)));
  SetPreviousData(PreviousDataKey, 'CatArchive', IntToStr(Ord(ChkArchive.Checked)));
  SetPreviousData(PreviousDataKey, 'OptDesktop', IntToStr(Ord(ChkDesktop.Checked)));
  SetPreviousData(PreviousDataKey, 'OptContext', IntToStr(Ord(ChkContext.Checked)));
  SetPreviousData(PreviousDataKey, 'OptCli', IntToStr(Ord(ChkCli.Checked)));
  SetPreviousData(PreviousDataKey, 'OptOcr', IntToStr(Ord(ChkOcr.Checked)));
  SetPreviousData(PreviousDataKey, 'OptYt', IntToStr(Ord(ChkYt.Checked)));
end;
