"""La classifica per l'asta: quanto vale ogni giocatore, per ruolo, alla luce
del dossier.

Il listone dice cosa il mercato si aspetta ad agosto. Il dossier dice cosa e'
successo da allora: chi gioca, chi e' rotto, che voti prende, chi tira i
rigori. Qui i due si incontrano in un numero solo, i **fantapunti attesi a
giornata**, costruito in tre pezzi che si possono spiegare a voce:

1. **Voto atteso**: parte dall'aspettativa del listone (chi costa di piu' nel
   suo ruolo e' atteso piu' in alto) e si sposta verso la media Gazzetta man
   mano che i voti si accumulano. Con 3 voti la Gazzetta pesa gia' il 60%.
2. **Bonus attesi**: gol e assist visti nelle pagelle, piu' un'aspettativa di
   ruolo e prezzo per chi non ha ancora segnato; il rigorista prende un extra.
3. **Disponibilita'**: quante volte e' finito in pagella rispetto alle giornate
   giocate (in pagella ci vai se giochi), corretta se l'ultima notizia lo da'
   infortunato: dalle note si ricava la data di rientro e si toglie la quota
   di giornate che perde da qui a fine stagione.

atteso = disponibilita' x (voto atteso + bonus attesi)

Il **verdetto** confronta la posizione per atteso con la posizione per prezzo
dentro il ruolo: chi sta molto piu' in alto per atteso che per prezzo e' un
affare (▲), chi sta molto piu' in basso e' da lasciare ad altri (▼).

I voti sono quelli della Gazzetta, non quelli della lega: un termometro,
non la verita'. Ogni numero e' accompagnato dal suo perche' in parole.

Uso:
    python3 motore/classifica_asta.py          # scrive report/CLASSIFICA.md e aggiorna report/dossier-app.json
"""

import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from regole import SLOT, SQUADRE_PER_LEGA
import dossier as modulo_dossier

USCITA_MD = RADICE / "report" / "CLASSIFICA.md"
USCITA_APP = RADICE / "report" / "dossier-app.json"

NOME_RUOLO = {"P": "Portieri", "D": "Difensori", "C": "Centrocampisti", "A": "Attaccanti"}
# quanti ne compra il mercato: dentro questi il listone ha un prezzo vero
COMPRATI = {r: SLOT[r] * SQUADRE_PER_LEGA for r in SLOT}

# Voto atteso a priori: dal peggiore al migliore del ruolo (per prezzo).
VOTO_PRIORI = {"P": (5.7, 6.4), "D": (5.8, 6.4), "C": (5.8, 6.5), "A": (5.7, 6.5)}
# Bonus a priori per giornata, dal peggiore al migliore del ruolo. I portieri
# hanno il malus dei gol subiti, che qui vale come bonus negativo medio, piu' il
# +1 della porta inviolata (dal 13/10/2026): circa una volta su dieci per le
# difese peggiori, una su due e mezza per le migliori (giornate 1-6). Era
# (-1.4, -0.8), senza l'imbattuto.
BONUS_PRIORI = {"P": (-1.3, -0.4), "D": (0.0, 0.5), "C": (0.1, 1.0), "A": (0.3, 1.7)}
# Disponibilita' a priori: chi costa e' titolare, chi vale 1 e' una scommessa.
DISP_PRIORI = (0.35, 0.9)
# Il rigorista designato: nel 2025/26 79 rigori segnati in 380 partite, cioe'
# uno ogni dieci partite a squadra, +3 x 0.1 = 0.3 a giornata. Era 0.6 (un
# rigore ogni 4 giornate), il doppio del dato: deciso con Marco il 7/10/2026.
EXTRA_RIGORISTA = 0.3
# Quanto pesa la Gazzetta contro il listone: n / (n + PESO_PRIORI). I bonus
# sono piu' rumorosi dei voti (un gol in tre partite non fa una stagione),
# quindi il loro prior pesa di piu'.
PESO_PRIORI = 2.0
PESO_PRIORI_BONUS = 4.0
# Soglie del verdetto: quante posizioni di differenza, in frazione del ruolo
SOGLIA_VERDETTO = 0.12

# --- Quanto dura uno stop ---
# Fino al 17/12/2026 contavano le parole: "gennaio" o "2027" valevano sempre mezza
# stagione persa. Giusto a settembre, sbagliato a meta' dicembre, quando sono due
# giornate. Adesso dalle note si ricava una data, e si contano le giornate.
STOP_STAGIONE = re.compile(r"(?<!rischio )(?<!rischio di )(crociato|stagione (?:\w+ )?finita)", re.I)
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
        "settembre", "ottobre", "novembre", "dicembre"]
NUMERI = {"un": 1, "uno": 1, "una": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7,
          "otto": 8, "nove": 9, "dieci": 10, "un paio di": 2, "qualche": 3, "alcuni": 3, "alcune": 3}
GIORNI = {"giorn": 1, "settiman": 7, "mes": 30}
_NUMERO = r"(\d+|" + "|".join(sorted(NUMERI, key=len, reverse=True)) + ")"
# "due mesi e mezzo", "6-8 settimane", "2 o 3 mesi"; non "da un mese" ne' "due mesi fa", che guardano indietro
DURATA = re.compile(r"(?<!\bda )(?<!\w)(?:" + _NUMERO + r"\s*(?:-|/|o|a)\s*)?" + _NUMERO
                    + r"\s+(giorn|settiman|mes)\w*\b( e mezzo)?(?!\s+fa\b)", re.I)
GIORNO_MESE = re.compile(r"\b(\d{1,2})\s*(?:/\s*(1[0-2]|0?[1-9])\b(?!/)|(" + "|".join(MESI) + r")\b)", re.I)
SOLO_MESE = re.compile(r"(inizio|prim[ai] \w+ di|meta'?|metà|fine)?\s*(?:di |del mese di )?\b(" + "|".join(MESI) + r")\b( inoltrato)?", re.I)
GIORNO_DEL_MESE = {"inizio": 5, "meta": 15, "metà": 15, "fine": 28, "prima": 7, "primi": 7}
STOP_LUNGO = re.compile(r"(molto lungo|lungo stop|fuori a lungo|a lungo fuori|lungodegente|tempi di recupero lunghi)", re.I)
# Senza nessun tempo scritto, quanto dura di solito uno stop cosi' (giorni dalla nota)
STOP_TIPICO = [(re.compile(r"(operat|operazione|intervento chirurgico|frattur)", re.I), 60),
               (re.compile(r"(lesione|stirament)", re.I), 30), (re.compile(""), 10)]
# Chi doveva gia' essere tornato e non c'e' ancora: si concede un'altra settimana e mezza
RITARDO = 10
# Le note scritte a ridosso dell'ultima si completano a vicenda; quelle piu' vecchie sono superate
NOTE_VICINE = 21
# L'inizio delle giornate che mancano. Fino alla 21ª sono date gia' uscite; dalla
# 22ª una a settimana, con una sosta a fine marzo: e' una stima, e basta a contare.
INIZIO_PROSSIME = {16: "2026-12-18", 17: "2027-01-02", 18: "2027-01-05", 19: "2027-01-09", 20: "2027-01-15",
                   21: "2027-01-22"}
SOSTA_MARZO = date(2027, 3, 22)


def percentile_per_prezzo(voci):
    """0 per il piu' economico del ruolo, 1 per il piu' caro, fra i comprati.
    Chi e' fuori dai comprati (vale 1) sta a zero."""
    out = {}
    for r in SLOT:
        gruppo = sorted([g for g in voci if g["r"] == r], key=lambda g: -g["pr"])
        n = min(len(gruppo), COMPRATI[r])
        for i, g in enumerate(gruppo):
            out[g["n"]] = max(0.0, 1 - i / max(1, n - 1)) if i < n else 0.0
    return out


def interpola(coppia, p):
    return coppia[0] + (coppia[1] - coppia[0]) * p


# Quanti voti servono, per una squadra in una giornata, per dire che di quella
# giornata sappiamo chi ha giocato. In una pagella ci sono 11-14 nomi: sotto
# questa soglia abbiamo solo briciole e non possiamo dedurre le assenze.
COPERTURA_MINIMA = 8


def giornate_per_squadra(dossier, listone_per_nome):
    """Per ogni squadra due insiemi di giornate:

    - **giocate**: tutte quelle che ha davvero disputato. Il campionato non
      salta giornate, quindi se un suo giocatore ha un voto alla 3ª allora la
      1ª e la 2ª le ha giocate per forza, anche se in archivio non abbiamo
      quelle pagelle. E' il denominatore del "3/4" che si legge nell'app.
    - **coperte**: quelle di cui abbiamo abbastanza voti da sapere chi era in
      campo. Solo su queste si puo' stimare la disponibilita': dove le pagelle
      mancano, un giocatore non risulta assente, risulta ignoto.

    Prima contavo solo le giornate con voti: della 1ª giornata abbiamo le
    pagelle di una partita sola, e quindici squadre su venti risultavano ferme
    a due giornate invece di tre."""
    conteggio = {}
    for nome, v in dossier["giocatori"].items():
        squadra = listone_per_nome.get(nome, {}).get("sq")
        if not squadra:
            continue
        for x in modulo_dossier.voti_utili(v)[0]:
            conteggio[(squadra, x["g"])] = conteggio.get((squadra, x["g"]), 0) + 1
    per_squadra = {}
    for (squadra, g), quanti in conteggio.items():
        voce = per_squadra.setdefault(squadra, {"massima": 0, "coperte": set()})
        voce["massima"] = max(voce["massima"], g)
        if quanti >= COPERTURA_MINIMA:
            voce["coperte"].add(g)
    for squadra, voce in per_squadra.items():
        voce["giocate"] = set(range(1, voce["massima"] + 1))
    return per_squadra


def giornate_giocate(dossier, listone_per_nome=None):
    """Le giornate della squadra piu' avanti: serve per il titolo del
    rapporto. Il conto che vale e' quello per squadra."""
    if listone_per_nome:
        per_squadra = giornate_per_squadra(dossier, listone_per_nome)
        return max((v["massima"] for v in per_squadra.values()), default=0)
    return max((x["g"] for v in dossier["giocatori"].values() for x in modulo_dossier.voti_utili(v)[0]), default=0)


def bonus_da_eventi(voti, ruolo):
    """Gol, assist, ammonizioni, espulsioni, rigori e gol subiti letti dagli
    eventi delle pagelle: un conteggio prudente, quello che il testo dice
    chiaro. Per i portieri i gol sono quelli subiti, mai quelli fatti."""
    tot = 0.0
    for x in voti:
        # con i file ufficiali il bonus non si deduce: e' la differenza fra
        # fantavoto e voto, contata dalla lega stessa. Il parsing del testo
        # qui sotto resta per i voti che arrivano da un racconto (tabellini,
        # pagelle incollate) e non portano il fantavoto.
        if x.get("fv") is not None:
            tot += x["fv"] - x["v"]
            continue
        ev = (x.get("ev") or "").lower()
        if not ev:
            continue
        # prima i gol subiti, cosi' "3 gol subiti" non diventa una tripletta
        m = re.search(r"(\d+)\s*gol subit", ev)
        subiti = int(m.group(1)) if m else 0
        # via anche i gol degli altri ("assist per il gol di Malen") e quelli non validi
        ev_pulito = re.sub(r"\d+\s*gol subit\w*|gol subit\w*|gol annullat\w*|gol sbagliat\w*|gol mangiat\w*|gol divorat\w*|(per|sul|del|il)\s+gol\s+d\w*\s+\S+|gol\s+d[ie]\s+[A-Z]\S*", " ", ev, flags=re.I)
        if ruolo == "P":
            tot -= subiti
            if "rigore parato" in ev or "para un rigore" in ev or "para il rigore" in ev: tot += 3
        else:
            m = re.search(r"(\d+)\s*gol", ev_pulito)
            gol = int(m.group(1)) if m else (1 if re.search(r"\bgol\b|\brete\b|doppietta|tripletta", ev_pulito) else 0)
            if "doppietta" in ev_pulito: gol = max(gol, 2)
            if "tripletta" in ev_pulito: gol = max(gol, 3)
            if "autogol" in ev or "autorete" in ev: gol = max(0, gol - 1); tot -= 2
            m = re.search(r"(\d+)\s*assist", ev)
            assist = int(m.group(1)) if m else (1 if "assist" in ev else 0)
            tot += 3 * gol + assist
            if "rigore sbagliato" in ev or "rigore fallito" in ev or ("sbaglia" in ev and "rigor" in ev): tot -= 3
        if "ammonit" in ev or "giallo" in ev: tot -= 0.5
        if "espuls" in ev or "rosso" in ev: tot -= 1
    return tot


def inizi_giornate():
    """La data d'inizio di ogni giornata dalla 16ª alla 38ª."""
    inizi = {n: date.fromisoformat(d) for n, d in INIZIO_PROSSIME.items()}
    for n in range(max(inizi) + 1, 39):
        inizi[n] = inizi[n - 1] + timedelta(days=7)
        if inizi[n - 1] < SOSTA_MARZO <= inizi[n]:
            inizi[n] += timedelta(days=7)
    return inizi


def rientro_da_nota(testo, scritta):
    """La data di rientro che si legge in una nota scritta quel giorno, o None.
    Se la nota dice piu' tempi vale il piu' lungo: "45 giorni, rientro a meta'
    febbraio" e' febbraio."""
    date_lette = []

    def aggiungi(anno, mese, giorno):
        try:
            d = date(anno, mese, giorno)
        except ValueError:
            return
        if d <= scritta:
            d = date(anno + 1, mese, giorno if (mese, giorno) != (2, 29) else 28)
        # un mese lontano piu' di otto mesi e' quasi sempre quello passato ("la lesione di novembre")
        if (d - scritta).days <= 240:
            date_lette.append(d)

    for m in GIORNO_MESE.finditer(testo):
        mese = int(m.group(2)) if m.group(2) else MESI.index(m.group(3).lower()) + 1
        aggiungi(scritta.year, mese, int(m.group(1)))
    senza_giorni = GIORNO_MESE.sub(" ", testo)
    for m in SOLO_MESE.finditer(senza_giorni):
        # "cerca un centravanti per gennaio" e "contratto in scadenza a giugno" non sono rientri
        if re.search(r"(\bper|mercato di|scadenza (a|nel|il))\s*$", senza_giorni[:m.start(2)], re.I):
            continue
        quando = (m.group(1) or "").lower().replace("'", "").split(" ")[0]
        giorno = 20 if m.group(3) else GIORNO_DEL_MESE.get(quando, 15)
        aggiungi(scritta.year, MESI.index(m.group(2).lower()) + 1, giorno)
    for m in DURATA.finditer(testo):
        n = m.group(2).lower()
        if n == "qualche" and m.group(3).lower() == "giorn":
            continue  # "qualche giorno di riposo" non e' un tempo di recupero
        giorni = (int(n) if n.isdigit() else NUMERI[n]) * GIORNI[m.group(3).lower()]
        if m.group(4):
            giorni += GIORNI[m.group(3).lower()] // 2
        date_lette.append(scritta + timedelta(days=giorni))
    if not date_lette:
        # "torna nel 2027", "2026 finito": si sa solo che salta quel che resta dell'anno
        if str(scritta.year + 1) in testo or re.search(rf"(natale|{scritta.year} e' finito|{scritta.year} finito)", testo, re.I):
            oltre = re.search(r"non (rientra|torna)\b[^,;.]*inizio", testo, re.I)
            date_lette.append(date(scritta.year + 1, 2, 1) if oltre else date(scritta.year + 1, 1, 5))
    if STOP_LUNGO.search(testo):
        date_lette.append(scritta + timedelta(days=60))
    return max(date_lette) if date_lette else None


def stop_infortunio(voce, oggi=None):
    """Quanto dura lo stop: (fattore, parola). Il fattore e' la quota delle
    giornate rimaste che giochera', la parola dice da dove viene il conto."""
    oggi = oggi or date.today()
    note = [n for n in voce["note"] if n["tipo"] == "infortunio"]
    if not note:
        return 0.97, "stop non quantificato"
    # tutte le note di infortunio recenti, perche' l'ultima e' spesso generica
    # ("indisponibile") e la diagnosi sta in quella prima
    recenti = sorted(note, key=lambda n: n["data"], reverse=True)[:3]
    testo = " ".join(n["testo"] for n in recenti)
    if STOP_STAGIONE.search(testo):
        return 0.25, "stop di stagione"
    ultima = date.fromisoformat(recenti[0]["data"])
    letti = []  # (data della nota, rientro, il rientro e' scritto nella nota?)
    for n in recenti:
        quando = date.fromisoformat(n["data"])
        d = rientro_da_nota(n["testo"], quando)
        if d:
            letti.append((quando, d, True))
        elif STOP_TIPICO[0][0].search(n["testo"]):
            # un'operazione senza tempi scritti pesa piu' di un "5 giorni" di prima
            letti.append((quando, quando + timedelta(days=STOP_TIPICO[0][1]), False))
    # la stima cade appena una nota dello stesso giorno o successiva scrive una data
    scritte = [quando for quando, _, scritto in letti if scritto]
    letti = [x for x in letti if x[2] or not scritte or x[0] > max(scritte)]
    scelti = [x for x in letti if (ultima - x[0]).days <= NOTE_VICINE] or letti
    if scelti:
        _, rientro, scritto = max(scelti, key=lambda x: x[1])
    else:
        giorni = next(g for parole, g in STOP_TIPICO if parole.search(testo))
        rientro, scritto = ultima + timedelta(days=giorni), False
    fonte = "rientro verso il" if scritto else "tempi non scritti, stimo il"
    if rientro <= oggi:
        rientro = oggi + timedelta(days=RITARDO)
        fonte = "in ritardo sui tempi, stimo il" if scritto else fonte
    restano = [d for d in inizi_giornate().values() if d >= oggi]
    perse = sum(d < rientro for d in restano)
    fattore = max(0.25, 1 - perse / len(restano)) if restano else 1.0
    salta = "non salta giornate" if not perse else f"salta {'una giornata' if perse == 1 else f'{perse} giornate'}"
    return round(fattore, 2), f"{fonte} {rientro.day}/{rientro.month}, {salta}"


def valuta(g, voce, pct, squadra):
    """Il numero e il suo perche', per un giocatore."""
    r = g["r"]
    perche = []
    voti, scala = modulo_dossier.voti_utili(voce) if voce else ([], modulo_dossier.SCALA_LEGA)
    n = len(voti)
    voto_priori = interpola(VOTO_PRIORI[r], pct)
    bonus_priori = interpola(BONUS_PRIORI[r], pct)
    disp_priori = interpola(DISP_PRIORI, pct)

    if n:
        media = sum(x["v"] for x in voti) / n
        peso = n / (n + PESO_PRIORI)
        voto = voto_priori * (1 - peso) + media * peso
        bonus_visti = bonus_da_eventi(voti, r) / n
        peso_b = n / (n + PESO_PRIORI_BONUS)
        bonus = bonus_priori * (1 - peso_b) + bonus_visti * peso_b
        etichetta = "della lega" if scala == modulo_dossier.SCALA_LEGA else "Gazzetta"
        perche.append(f"{n} vot{'o' if n == 1 else 'i'} {etichetta}, media {media:.2f}")
        if abs(bonus_visti) > 0.4:
            perche.append(f"bonus visti {bonus_visti:+.1f} a partita")
    else:
        voto, bonus = voto_priori, bonus_priori
        perche.append("mai in pagella finora" if squadra else "nessun voto ancora")

    # Due conti diversi, e la differenza conta:
    # - giocate: le giornate che la sua squadra ha disputato (il "3/4" da mostrare)
    # - coperte: quelle di cui abbiamo le pagelle, le uniche su cui si puo'
    #   stimare quanto gioca. Dove le pagelle mancano non e' assente: e' ignoto.
    giocate = squadra.get("giocate", set()) if squadra else set()
    coperte = squadra.get("coperte", set()) if squadra else set()
    G = len(giocate)
    pres = len({x["g"] for x in voti if x["g"] in giocate}) if G else 0
    pres_note = len({x["g"] for x in voti if x["g"] in coperte})
    C = len(coperte)
    if C:
        disp_viste = pres_note / C
        peso_d = C / (C + 2)
        disp = disp_priori * (1 - peso_d) + disp_viste * peso_d
        if pres == G:
            perche.append(f"sempre in campo ({pres}/{G})")
        elif pres_note == 0:
            perche.append(f"mai in campo ({pres}/{G})")
        else:
            perche.append(f"in campo {pres}/{G}")
        if C < G:
            mancanti = sorted(giocate - coperte)
            perche.append("di " + ("una giornata" if len(mancanti) == 1 else f"{len(mancanti)} giornate")
                          + f" (la {', la '.join(str(x) for x in mancanti)}ª) non abbiamo le pagelle")
    else:
        disp = disp_priori

    if voce:
        if voce["rigorista"] == "si":
            bonus += EXTRA_RIGORISTA
            perche.append("rigorista")
        elif voce["rigorista"] == "dubbio":
            bonus += EXTRA_RIGORISTA / 2
            perche.append("rigorista in dubbio")
        if voce["stato"] == "infortunato":
            fattore, parola = stop_infortunio(voce)
            disp *= fattore
            perche.append(f"INFORTUNATO, {parola}")
        elif voce["stato"] == "squalificato":
            disp *= 0.85
            perche.append("squalificato")
        # l'ultima parola sulle gerarchie, se e' fresca
        gerarchie = [x for x in voce["note"] if x["tipo"] in ("titolare", "panchina")]
        if gerarchie:
            u = max(gerarchie, key=lambda x: x["data"])
            if u["tipo"] == "panchina":
                disp *= 0.85
                perche.append(f"panchina secondo il {u['data'][8:]}/{u['data'][5:7]}")
            else:
                disp = min(1.0, disp * 1.05)

    atteso = disp * (voto + bonus)
    return {
        "atteso": round(atteso, 2), "voto": round(voto, 2), "bonus": round(bonus, 2),
        "disp": round(disp, 2), "perche": perche,
        # presenze su giornate giocate dalla squadra: il "3/4" che Marco vuole vedere
        "pres": pres, "gs": G, "cop": C,
    }


def classifica(listone, dossier):
    voci = listone["listone"]
    pct = percentile_per_prezzo(voci)
    per_nome = {g["n"]: g for g in voci}
    per_squadra = giornate_per_squadra(dossier, per_nome)
    G = giornate_giocate(dossier, per_nome)
    righe = []
    for g in voci:
        voce = dossier["giocatori"].get(g["n"])
        v = valuta(g, voce, pct[g["n"]], per_squadra.get(g["sq"]))
        v.update({"n": g["n"], "sq": g["sq"], "r": g["r"], "pr": g["pr"], "qt": g["qt"],
                  "tt": g["tt"].get("equilibrio", next(iter(g["tt"].values()))) if isinstance(g["tt"], dict) else g["tt"]})
        righe.append(v)
    # verdetto: posizione per atteso contro posizione per prezzo, nel ruolo
    for r in SLOT:
        gruppo = [x for x in righe if x["r"] == r]
        per_prezzo = {x["n"]: i for i, x in enumerate(sorted(gruppo, key=lambda x: -x["pr"]))}
        per_atteso = {x["n"]: i for i, x in enumerate(sorted(gruppo, key=lambda x: -x["atteso"]))}
        soglia = max(3, int(len(gruppo) * SOGLIA_VERDETTO))
        for x in gruppo:
            x["pos_prezzo"] = per_prezzo[x["n"]] + 1
            x["pos_atteso"] = per_atteso[x["n"]] + 1
            delta = per_prezzo[x["n"]] - per_atteso[x["n"]]
            # fuori dai comprati il prezzo e' 1 per tutti: il confronto non dice niente
            if x["pos_prezzo"] > COMPRATI[r] and x["pos_atteso"] > COMPRATI[r]:
                x["verdetto"] = ""
            elif delta >= soglia:
                x["verdetto"] = "su"
            elif delta <= -soglia:
                x["verdetto"] = "giu"
            else:
                x["verdetto"] = ""
    return righe, G


def scrivi_md(righe, G, quanti=45):
    out = [f"# Classifica per l'asta — {date.today().strftime('%d/%m/%Y')}", "",
           f"Fantapunti attesi a giornata, con fino a {G} giornate di voti ufficiali della lega (Leghe Fantacalcio) nel dossier "
           "(la disponibilita' di ognuno e' contata sulle giornate che la SUA squadra ha giocato). "
           "atteso = disponibilità × (voto atteso + bonus attesi). ▲ vale più di quanto costa, ▼ meno. "
           "Tetto: piano equilibrio. Privato: non va su GitHub.", ""]
    for r in SLOT:
        gruppo = sorted([x for x in righe if x["r"] == r], key=lambda x: -x["atteso"])[:quanti]
        out += [f"## {NOME_RUOLO[r]}", "", "| # | | giocatore | squadra | mercato | tetto | atteso | pres | voto | bonus | disp | perché |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for i, x in enumerate(gruppo, 1):
            v = {"su": "▲", "giu": "▼"}.get(x["verdetto"], "")
            out.append(f"| {i} | {v} | **{x['n']}** | {x['sq']} | {x['pr']:.0f} | {x['tt']} | **{x['atteso']:.2f}** | {x['pres']}/{x['gs']} | {x['voto']:.2f} | {x['bonus']:+.2f} | {x['disp']:.2f} | {'; '.join(x['perche'])} |")
        out.append("")
        affari = [x for x in sorted([x for x in righe if x["r"] == r], key=lambda x: -x["atteso"]) if x["verdetto"] == "su"][:8]
        trappole = [x for x in sorted([x for x in righe if x["r"] == r], key=lambda x: -x["pr"]) if x["verdetto"] == "giu"][:8]
        if affari:
            out.append("**Affari** (valgono più di quanto costano): " + ", ".join(f"{x['n']} ({x['pr']:.0f} → atteso {x['atteso']:.2f})" for x in affari))
        if trappole:
            out.append("**Da lasciare agli altri** (costano più di quanto valgono ora): " + ", ".join(f"{x['n']} ({x['pr']:.0f}, {x['perche'][-1] if x['perche'] else ''})" for x in trappole))
        out.append("")
    USCITA_MD.write_text("\n".join(out), encoding="utf-8")


def aggiorna_app(righe, dossier, listone_per_nome):
    """Aggiunge a report/dossier-app.json il consiglio per ogni giocatore del
    listone: atteso, verdetto e perche'. Chi non ha note ne' voti entra con il
    solo consiglio: anche il terzo portiere da 1 credito ha i suoi punti,
    perche' all'asta si sceglie anche quello (dal 7/10/2026, prima solo chi
    aveva un prezzo vero)."""
    blocco = modulo_dossier.esporta(dossier, listone_per_nome)
    giocatori = blocco["giocatori"]
    for x in righe:
        voce = giocatori.setdefault(x["n"], {"st": "ok", "v": [], "n": []})
        voce["c"] = {"at": x["atteso"], "ve": x["verdetto"], "mo": "; ".join(x["perche"]),
                     "pr": x["pres"], "gs": x["gs"], "co": x["cop"]}
    blocco["giornate"] = giornate_giocate(dossier, listone_per_nome)
    USCITA_APP.write_text(json.dumps(blocco, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return blocco


def genera():
    """Classifica, file privato e blocco per l'app in un colpo: e' quello che
    chiama anche invia_listone.py, cosi' il consiglio parte sempre aggiornato."""
    listone = json.loads((RADICE / "report" / "listone.json").read_text(encoding="utf-8"))
    dossier = modulo_dossier.carica()
    if not dossier["giocatori"]:
        sys.exit("Il dossier e' vuoto: prima leggi qualche giornale (leggi_gazzetta.py, dossier.py importa).")
    righe, G = classifica(listone, dossier)
    scrivi_md(righe, G)
    blocco = aggiorna_app(righe, dossier, {g["n"]: g for g in listone["listone"]})
    return righe, G, blocco


def main():
    righe, G, blocco = genera()
    print(f"{len(righe)} giocatori valutati con {G} giornate di voti → {USCITA_MD.relative_to(RADICE)}, consiglio per {sum(1 for v in blocco['giocatori'].values() if 'c' in v)} nell'app")
    for r in SLOT:
        top = sorted([x for x in righe if x["r"] == r], key=lambda x: -x["atteso"])[:8]
        print(f"  {r}: " + ", ".join(f"{x['n']} {x['atteso']:.2f}{'▲' if x['verdetto']=='su' else '▼' if x['verdetto']=='giu' else ''}" for x in top))


if __name__ == "__main__":
    main()
