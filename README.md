# Ion Reporter variánsexportáló

Ez a kis program egy Ion Reporter-analízis variánslistáit tölti le a Thermo Fisher Ion Reporter
szerveréről, majd az analízis munkafolyamatától (workflow) függően táblázatkezelőben megnyitható
táblázatkezelőben megnyitható Excel-munkafüzetet (xlsx) készít belőlük.

Elsősorban azt a hiányt pótolja, hogy az **Oncomine Extended (5.20)** szűrőlánc eredménye nem
tölthető le közvetlenül: a program a szűretlen variánslistára maga alkalmazza ennek a szűrőláncnak
a szabályait (*emuláció*), így ugyanazt a variánslistát kapjuk, mint amit az Ion Reporter felületén
látnánk.

## Tartalom

- [Mire van szükség?](#mire-van-szükség)
- [Használat](#használat)
- [Kimeneti fájlok](#kimeneti-fájlok)
- [A feldolgozási folyamat](#a-feldolgozási-folyamat)
- [Korlátok, tudnivalók](#korlátok-tudnivalók)
- [Fájlok a mappában](#fájlok-a-mappában)

## Mire van szükség?

- **Python 3.12** vagy újabb. A `rich` csomag a telepítéskor automatikusan települ.
- **API-token**: az Ion Reporter személyes hozzáférési kulcsa egyetlen sorban, az `api_token` nevű
  fájlban, abban a mappában, ahonnan a programot indítjuk (az aktuális munkamappában).

> ⚠️ Az `api_token` fájl jelszóként kezelendő: ne küldjük el e-mailben, ne töltsük fel közös
> tárhelyre vagy verziókezelőbe. Aki ismeri, a nevünkben hozzáfér az Ion Reporter-adatainkhoz.

## Telepítés

A projekt csomagként telepíthető. A projekt mappájában (ahol a `pyproject.toml` található):

```powershell
python -m venv venv
venv\Scripts\activate
pip install .                # csak a program
pip install -e ".[test]"     # fejlesztéshez: szerkeszthető telepítés, tesztcsomagokkal
```

A telepítés után a `ir-client` parancs érhető el; ugyanez `python -m ir_export` formában is
indítható. A programot az `api_token` és az `analyses_summary.json` fájl mappájából indítsuk, mert
ezeket az aktuális munkamappában keresi.

## Használat

A programot parancssorból indítjuk. Két mód van:

**1. Köteg (batch) kiválasztása – ajánlott.** A program az `analyses_summary.json` fájlból dátum
(indítás napja) és munkafolyamat szerint csoportosítja az analíziseket. Ha ez a fájl nincs meg, a
program az API-ból (`view=summary`) automatikusan letölti. Egy köteg az adott napon,
adott munkafolyamattal indított összes analízist jelenti. Nem kell az analízisek nevét és azonosítóját
megadni:

```powershell
ir-client --list      # kötegek listázása, feldolgozás nélkül
ir-client             # kötegek listázása, majd a kiválasztott sorszámok feldolgozása
```

A kiválasztásnál egy vagy több sorszámot adhatunk meg, például `1`, `1,3` vagy `2-5,7`; üres
bevitellel kilépünk. A kiválasztott analíziseket az Ion Reporterből minden alkalommal frissen
lekérdezzük, majd feldolgozzuk. Ha egy analízis státusza nem `SUCCESSFUL`, vagy a letöltés /
feldolgozás hibázik, a program piros `[error]` jelzéssel kiírja a problémát, és a köteg többi
analízisével folytatja. Ha volt hiba, a program hibakóddal (1) fejeződik be.

**2. Egyetlen analízis.** Elég az analízis **nevét** megadni a `--name` kapcsolóval. Az azonosítót
a program a helyi összefoglalóból (`analyses_summary.json`) keresi ki. Ha a név nincs benne, töröljük
a fájlt, hogy a program újra letöltse:

```powershell
python -m ir_export --name "4223_26_v2_ede7324f-78be-451d-8af5-5f735a02ebfb"
```

| Kapcsoló        | Jelentés                                                             | Alapérték   |
|-----------------|----------------------------------------------------------------------|-------------|
| `--list`        | Kötegek (indítás dátuma + munkafolyamat) listázása, majd kilépés. Alapértelmezés szerint a legfrissebb 20 | ki          |
| `--show-all`    | A kötegek listázásakor (`--list` vagy a választó) az összes köteget mutatja | ki          |
| `--name`        | Egyetlen analízis feldolgozása a neve alapján                        | –           |
| `--out`         | A kimeneti mappa; minden analízis külön almappát kap                 | `downloads` |
| `-v, --verbose` | Részletes naplózás (letöltések, feldolgozási lépések) hibakereséshez | ki          |

Alapértelmezés szerint a program köteg feldolgozásakor analízisenként csak a haladást írja ki,
a sorszámmal és az analízis nevével, hibák esetén pedig a hibát:

```text
1/10 4223_26_v2_ede7324f-78be-451d-8af5-5f735a02ebfb
2/10 4223_26_v2_0a1b2c3d-...
ERROR: [error] 4223_26_v2_0a1b2c3d-...: status is 'FAILED', expected SUCCESSFUL; skipped
Done
```

A részletes naplót (letöltések, feldolgozási lépések) a `-v` kapcsolóval kérhetjük.

Hiba esetén (például érvénytelen token, rossz analízisnév vagy hálózati hiba) a program egy rövid
hibaüzenettel áll le, és félbemaradt fájlt nem hagy maga után.

## Kimeneti fájlok

```text
downloads/
├── raw/                                   ← az Ion Reporterből letöltött eredeti ZIP-fájlok
│   ├── <analízis>_<időbélyeg>_Filtered.zip    (szűrt variánsok)
│   └── <analízis>_<időbélyeg>_All.zip         (összes variáns)
└── <analízis neve>/
    └── OCA_<szám>.xlsx                    ← egy munkafüzet két munkalappal:
                                             „variants" (az Ion Reporter által szűrt variánsok)
                                             és „extended" (az Oncomine Extended (5.20) szűrő emulált eredménye)
```

- **`OCA_<szám>.xlsx`** – egyetlen Excel-munkafüzet, ahol a `<szám>` az analízis nevének elején álló
  szám (pl. a `4083_26_v2_<uuid>` analízisből `OCA_4083.xlsx` lesz):
  - **`variants`** munkalap – az analízishez beállított szűrőlánccal (itt: *Oncomine Variants (5.20)*)
    az Ion Reporter által leszűrt variánsok, változtatás nélkül.
  - **`extended`** munkalap – az összes hívott variáns közül azok, amelyeken az
    *Oncomine Extended (5.20)* szűrőlánc átengedné őket (lásd lent). Csak akkor készül el, ha az
    emuláció lefut (lásd a folyamat lépéseit).

A munkafüzet oszlopai megegyeznek az Ion Reporter teljes (`-full.tsv`) exportjának oszlopaival.

## A feldolgozási folyamat

Jelenleg **egyetlen** feldolgozási lánc létezik, amely az
**Oncomine Comprehensive v3 – w4.3 – DNA – Single Sample** munkafolyamattal készült analízisekre
vonatkozik. A program a letöltött exportban található beállításfájlból
(`analysis_settings.txt`) olvassa ki, hogy melyik munkafolyamat és melyik szűrőlánc futott; más
munkafolyamat esetén a letöltés megtörténik, de munkafüzet nem készül (erről figyelmeztetést kapunk).

### A folyamat lépései

```mermaid
flowchart TD
    A(["Indítás: analízis neve és azonosítója"]) --> B["Analízis adatainak lekérdezése<br/>az Ion Reporter API-ból"]
    B --> C["Két ZIP-fájl letöltése:<br/>szűrt és összes variáns"]
    C --> D["Beállítások kiolvasása<br/>(analysis_settings.txt)"]
    D --> E{"Ismert a<br/>munkafolyamat?"}
    E -- "nem" --> X(["Figyelmeztetés,<br/>nincs feldolgozás"])
    E -- "igen: Oncomine Comprehensive v3<br/>w4.3 DNA Single Sample" --> F["Szűrt variánsok beolvasása<br/>(variants munkalap)"]
    F --> H{"A szűrőlánc<br/>Oncomine Variants (5.20)?"}
    H -- "nem" --> Y(["Az emuláció kimarad,<br/>csak a variants munkalap"])
    H -- "igen" --> I["Összes variáns beolvasása"]
    I --> J["Oncomine Extended (5.20)<br/>szűrő emulálása"]
    J --> K["extended munkalap"]
    F --> L
    K --> L[/"OCA_szám.xlsx"/]
```

### Az Oncomine Extended (5.20) szűrő emulációja

Egy variáns akkor kerül be az `extended` munkalapra, ha az alábbi négy feltétel
**közül legalább egy** teljesül rá:

```mermaid
flowchart LR
    V(["Hívott variáns"]) --> C1{"1. Oncomine-<br/>annotált?"}
    V --> C2{"2. CNV-hívás<br/>(GAIN / LOSS)?"}
    V --> C3{"3. Ritka, funkcionális<br/>kis variáns?"}
    V --> C4{"4. ClinVar szerint<br/>patogén?"}
    C1 -- "igen" --> K(["Megtartjuk"])
    C2 -- "igen" --> K
    C3 -- "igen" --> K
    C4 -- "igen" --> K
```

1. **Oncomine-annotáció** – az *Oncomine Variant Annotator v3.3* a variánshoz annotációt rendelt
   (például *Gain-of-Function* vagy *Loss-of-Function* génosztályt), vagyis ismert tumorbiológiai
   jelentőségű eltérésről van szó.
2. **Kópiaszám-változás** – a variáns típusa CNV, és a hívás eredménye amplifikáció (*GAIN*)
   vagy deléció (*LOSS*).
3. **Ritka, fehérjét érintő kis variáns** – az alábbiak **mindegyike** teljesül:
   - a variáns típusa SNV, inzerció/deléció (INDEL), MNV vagy összetett (MIXED);
   - a populációs adatbázisokban (dbSNP MAF, 5000 Exomes, ExAC) **nem szerepel**, vagy
     gyakorisága 0;
   - gyakori SNP-nek számító (MAF ≥ 1 %) SNV nem kerülhet be;
   - a variáns funkcionális hatása missense, nonsense, stop- vagy startkodon-vesztés, splice-
     variáns, illetve kereteltolódásos vagy keretet megtartó inzerció, deléció vagy
     blokkszubsztitúció; **vagy** a variáns splice site-ban helyezkedik el.
4. **ClinVar-besorolás** – a ClinVar *pathogenic* vagy *likely pathogenic* besorolást ad.
   Az *ellentmondó értelmezésű* („conflicting interpretations of pathogenicity”) bejegyzések
   önmagukban nem elegendőek.

## Korlátok, tudnivalók

- **Az emuláció paraméterei rekonstruáltak.** Az Ion Reporter nem teszi közzé a szűrőlánc
  pontos beállításait; a fenti szabályokat egy valódi Ion Reporter-exporttal vetettük össze
  (4223_26_v2 analízis: mind a 33 variánst visszaadta, többletvariáns nélkül). Más mintákon
  előfordulhat kisebb eltérés, ezért kétes esetben érdemes az Ion Reporter felületén is ellenőrizni
  az eredményt.
- **UCSC Common SNPs helyett közelítés.** Az exportban nincs UCSC Common SNPs oszlop, ezért a
  „gyakori SNP” fogalmát a dbSNP szerinti ≥ 1 %-os allélgyakorisággal közelítjük. Mivel a
  3. feltétel amúgy is csak a populációs adatbázisokban nem szereplő variánsokat engedi át,
  ennek a gyakorlatban nincs hatása.
- **Csak egy munkafolyamat támogatott.** Más munkafolyamatnál (például Oncomine BRCA) a ZIP-fájlok
  letöltődnek, de feldolgozás nem történik.
- **Ion Reporter-verzió.** A szabályok az Ion Reporter 5.20-hoz készültek; ha az analízis más
  verzióval futott, a program figyelmeztet, de a feldolgozást elvégzi.

## Fájlok a mappában

A program csomagként a `src/ir_export/` mappában van, a tesztek a `test/` mappában:

| Fájl                                  | Szerep                                                                 |
|---------------------------------------|------------------------------------------------------------------------|
| `pyproject.toml`                      | A csomag leírása, függőségei és a `ir-client` parancs                   |
| `src/ir_export/ir_client.py`          | A futtatandó program: parancssor, a letöltés és a feldolgozás vezérlése |
| `src/ir_export/__main__.py`           | A `python -m ir_export` indítás                                        |
| `src/ir_export/ir_api.py`             | Ion Reporter API-hívások, fájlletöltés, az `analyses_summary.json` kezelése |
| `src/ir_export/batches.py`            | Kötegek képzése (dátum + munkafolyamat), listázás és kiválasztás       |
| `src/ir_export/progress.py`           | Haladásjelző sor a terminálban                                         |
| `src/ir_export/interrupt.py`          | Ctrl+C kezelése                                                        |
| `src/ir_export/analysis_processing.py`| A feldolgozás közös kerete: beállítások, TSV-olvasás, xlsx-írás, munkafolyamat kiválasztása |
| `src/ir_export/pipelines/`            | A munkafolyamat-specifikus feldolgozások listája (`__init__.py`)       |
| `src/ir_export/pipelines/oncomine_v3.py` | Az Oncomine Comprehensive v3 feldolgozása és az Oncomine Extended-emuláció |
| `api_token`                           | Az Ion Reporter API-tokenje (bizalmas!), a futtatás mappájában          |
| `oncomine_extended_ground_truth.tsv`  | Az Ion Reporterből exportált referencia az emuláció ellenőrzéséhez     |
| `analysis_response.json`              | Példa az Ion Reporter API válaszára egy analízisről                   |
| `downloads/`                          | A letöltött és feldolgozott adatok                                     |
