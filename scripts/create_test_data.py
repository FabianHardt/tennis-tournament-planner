#!/usr/bin/env python3
"""
Erstellt Testdaten. Achtung: Die eingestellte Datenbank wird vorher geleert.

Aus einer Teilnehmerliste (ohne Angabe: erfundene Namen aus tests/fixtures/TN-beispiel.csv):
  --tn [DATEI]   Teams, Gruppen und Gruppenspiele mit Ergebnissen

Aus daten/TCW-2025.xlsm (nicht im Repo) in verschiedenen Turnierstufen:
  --registered   Nur Teams angemeldet (Spieler + Teams, kein Spielplan)
  --scheduled    Spielplan ausgelost (Gruppen + Matches ohne Ergebnisse)
  --prelim       Vorrunde erfasst (Gruppenspiele mit Ergebnissen)
  --ko           KO-Runde erfasst (vollständig, inkl. KO-Matches) - Default
"""
import sys
import os
import argparse
import random
import csv
from datetime import datetime, timedelta

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, WURZEL)

EXCEL = os.path.join(WURZEL, "daten", "TCW-2025.xlsm")
BEISPIEL_CSV = os.path.join(WURZEL, "tests", "fixtures", "TN-beispiel.csv")

from flask_migrate import upgrade

from tennis import create_app
from tennis.extensions import db
from tennis.models import Division, Player, Team, Group, Match, User, Participation
from tennis.wertung.tabellen import compute_standings

def create_admin_user():
    """Erstelle Admin-User"""
    print("👤 Erstelle Admin-User...")
    admin = User(username="admin", rolle="admin")
    admin.set_password("admin")
    db.session.add(admin)
    db.session.commit()

def generate_birth_year(min_age=30, max_age=80):
    """Zufälliges Geburtsjahr für Spieler zwischen min_age und max_age Jahren"""
    jahr = datetime.now().year
    return random.randint(jahr - max_age, jahr - min_age)

def geschlecht(kategorie):
    """Aus dem Kategorienamen; bei Mixed ist es aus den Daten nicht ableitbar."""
    if "Damen" in kategorie:
        return "Frau"
    return "Mann" if "Herren" in kategorie else None


def split_name(full_name):
    """Teilt einen vollständigen Namen in Vor- und Nachname"""
    if not full_name or not full_name.strip():
        return "", ""
    parts = full_name.strip().split()
    if len(parts) == 1:
        return "", parts[0]
    # Letztes Wort = Nachname, Rest = Vorname
    last_name = parts[-1]
    first_name = " ".join(parts[:-1])
    return first_name, last_name

def parse_tn_csv(tn_csv_path):
    """
    Teilnehmerliste einlesen - eine Zeile = ein Team!
    Struktur: {division_name: [team_data1, team_data2, ...]}
    Team-Daten enthalten die Spieler (1-3), die dieses Team bilden
    """
    division_teams = {}  # {division_name: [team_data, team_data, ...]}
    
    if not os.path.exists(tn_csv_path):
        print(f"⚠️  Datei nicht gefunden: {tn_csv_path}")
        return division_teams
    
    print(f"📖 Lese {tn_csv_path} (eine Zeile = ein Team)...")
    with open(tn_csv_path, 'r', encoding='utf-8') as f:
        reader = csv.reader(f, delimiter=';')
        for row_idx, row in enumerate(reader, start=1):
            if len(row) < 6:
                continue
            
            base_division = row[0].strip()  # Damen oder Herren
            division_name = row[1].strip() if len(row) > 1 and row[1].strip() else base_division
            phone = row[2].strip() if len(row) > 2 else ""
            
            # Spieler extrahieren (Triplets: Nachname, Vorname, Geburtsjahr, Verein)
            # Position: 3-6 (P1), 7-10 (P2), 11-14 (P3 optional)
            player_ranges = [(3, 4, 5, 6), (7, 8, 9, 10), (11, 12, 13, 14)]
            
            team_players = []
            for last_name_idx, first_name_idx, birth_year_idx, club_idx in player_ranges:
                if last_name_idx < len(row) and first_name_idx < len(row):
                    last_name = row[last_name_idx].strip()
                    first_name = row[first_name_idx].strip()
                    
                    if not last_name or not first_name:
                        continue
                    
                    # Vollständigen Namen zusammensetzen
                    full_name = f"{first_name} {last_name}"
                    
                    # Geburtsjahr auslesen
                    birth_year_str = row[birth_year_idx].strip() if birth_year_idx < len(row) else ""
                    try:
                        birth_year = int(birth_year_str) if birth_year_str else None
                    except ValueError:
                        birth_year = None
                    club_name = row[club_idx].strip() if club_idx < len(row) else ""
                    
                    team_players.append({
                        "name": full_name,
                        "birth_year": birth_year,
                        "club_name": club_name,
                        "mobile_phone": phone,
                    })
            
            # Team nur hinzufügen, wenn mindestens 2 Spieler vorhanden sind
            if len(team_players) >= 2:
                if division_name not in division_teams:
                    division_teams[division_name] = []
                division_teams[division_name].append(team_players)
    
    total_teams = sum(len(teams) for teams in division_teams.values())
    print(f"✓ {total_teams} Teams geladen")
    for div_name in sorted(division_teams.keys()):
        print(f"  - {div_name}: {len(division_teams[div_name])} Teams")
    
    return division_teams


def leere_datenbank():
    db.drop_all()
    db.session.execute(db.text("DROP TABLE IF EXISTS alembic_version"))
    db.session.commit()
    upgrade()


def create_test_data_from_tn(tn_csv_path):
    """
    Erstelle Testdaten aus einer Teilnehmerliste
    Eine Zeile der CSV = ein Team!
    """
    print("="*60)
    print("📊 ERSTELLE TESTDATEN AUS TEILNEHMERLISTE")
    print("="*60)
    
    division_teams = parse_tn_csv(tn_csv_path)
    
    if not division_teams:
        print("❌ Keine Teams gefunden!")
        sys.exit(1)
    
    app = create_app()
    
    with app.app_context():
        print("🔄 Lösche alte Daten...")
        leere_datenbank()
        
        # Konfiguration: Swiss-Modell deaktivieren
        from tennis.models import Setting
        import json as _json
        from datetime import date as _date, timedelta as _td
        _today = _date.today()
        _thu_offset = (3 - _today.weekday()) % 7 or 7  # Tage bis nächsten Donnerstag
        _thu = _today + _td(days=_thu_offset)
        _fri, _sat, _sun = _thu + _td(1), _thu + _td(2), _thu + _td(3)
        _day_times = _json.dumps([
            {"date": _thu.strftime("%Y-%m-%d"), "start": "16:00", "end": "21:00"},
            {"date": _fri.strftime("%Y-%m-%d"), "start": "16:00", "end": "21:00"},
            {"date": _sat.strftime("%Y-%m-%d"), "start": "11:00", "end": "21:00"},
            {"date": _sun.strftime("%Y-%m-%d"), "start": "11:00", "end": "18:00"},
        ])
        Setting.query.delete()
        db.session.add(Setting(key="swiss_enabled", value="false"))
        db.session.add(Setting(key="tournament_name", value="TC Wiehltal-Cup"))
        db.session.add(Setting(key="welcome_text", value="Das legendäre Doppelturnier in Oberberg!"))
        db.session.add(Setting(key="tournament_start_date", value=_thu.strftime("%Y-%m-%d")))
        db.session.add(Setting(key="tournament_end_date", value=_sun.strftime("%Y-%m-%d")))
        db.session.add(Setting(key="tournament_daily_start_time", value="16:00"))
        db.session.add(Setting(key="tournament_daily_end_time", value="21:00"))
        db.session.add(Setting(key="tournament_day_times", value=_day_times))
        db.session.commit()
        
        create_admin_user()
        
        division_results = {}
        
        # Division-Konfiguration
        division_config = {
            "Damen jung": {"min_age": 70, "color": "#FFB6C1", "num_groups": 4, "discipline": "Damen Doppel"},  # Rosa, 4 Gruppen fix
            "Herren jung": {"min_age": 85, "color": "#1E90FF", "discipline": "Herren Doppel"},     # Blau
            "Herren": {"min_age": 100, "color": "#00B050", "discipline": "Herren Doppel"},         # Grün
        }
        
        for division_name, teams_data in division_teams.items():
            if not teams_data:
                continue
                
            print(f"\n👥 Erstelle {division_name}-Division mit {len(teams_data)} Teams...")

            # Division erstellen mit Konfiguration
            config = division_config.get(division_name, {})
            division = Division(
                name=division_name,
                color=config.get("color", "#26c6da"),
                minimum_team_age=config.get("min_age", 0),
                scoring_format=config.get("scoring_format", "long_to_9"),
                discipline=config.get("discipline"),
            )
            db.session.add(division)
            db.session.commit()
            
            # Teams und Spieler erstellen
            created_teams = []
            all_players = []
            created_players_map = {}  # {player_hash -> player_obj} zur Deduplizierung
            
            for team_idx, team_players_data in enumerate(teams_data):
                if len(team_players_data) < 2:
                    continue  # Skip teams with less than 2 players
                
                # Spieler für dieses Team erstellen (oder suchen, falls bereits vorhanden)
                team_player_objs = []
                
                for player_data in team_players_data[:3]:  # Max 3 Spieler pro Team
                    # Hash für Deduplizierung (Same player shouldn't be created twice)
                    player_hash = f"{player_data['name']}_{player_data['birth_year']}"
                    
                    if player_hash in created_players_map:
                        # Spieler wurde bereits in diesem Durchlauf erstellt
                        team_player_objs.append(created_players_map[player_hash])
                    else:
                        birth_year = player_data.get("birth_year") or generate_birth_year()
                        first_name, last_name = split_name(player_data["name"])
                        player = Player(
                            first_name=first_name,
                            last_name=last_name,
                            fee=25.0,
                            division_id=None,
                            birth_year=birth_year,
                            gender=geschlecht(division_name),
                            club_name=player_data.get("club_name") or None,
                            mobile_phone=player_data.get("mobile_phone") or None,
                        )
                        db.session.add(player)
                        db.session.flush()  # Get the ID
                        
                        all_players.append(player)
                        team_player_objs.append(player)
                        created_players_map[player_hash] = player
                
                db.session.commit()
                
                # Team erstellen aus den 2-3 Spielern
                if len(team_player_objs) >= 2:
                    team_name = f"{team_player_objs[0].name.split()[-1]} / {team_player_objs[1].name.split()[-1]}"
                    team = Team(
                        name=team_name,
                        division_id=division.id,
                        player1_id=team_player_objs[0].id,
                        player2_id=team_player_objs[1].id,
                        player3_id=team_player_objs[2].id if len(team_player_objs) > 2 else None
                    )
                    db.session.add(team)
                    created_teams.append(team)
                    
                    if (team_idx + 1) % 5 == 0:
                        print(f"  ✓ {team_idx + 1} Teams erstellt...")
            
            db.session.commit()
            
            # Spieler in Division taggen (Participation)
            for player in all_players:
                participation = Participation(
                    player_id=player.id,
                    division_id=division.id,
                    status="active"
                )
                db.session.add(participation)
            db.session.commit()
            
            print(f"👥 {len(all_players)} Spieler und {len(created_teams)} Teams erstellt")
            
            if not created_teams:
                print(f"⚠️  Keine Teams in {division_name} erstellt!")
                division_results[division_name] = {
                    'division': division,
                    'players': [],
                    'teams': [],
                    'groups': []
                }
                continue
            
            print(f"📍 Erstelle {division_name}-Gruppen...")
            
            # Gruppen erstellen: fix aus config oder automatisch (ca. 4-6 Teams pro Gruppe)
            num_teams = len(created_teams)
            if config.get("num_groups"):
                num_groups = config["num_groups"]
            else:
                num_groups = max(2, num_teams // 6) if num_teams > 0 else 2
                if num_groups > 4:
                    num_groups = 4
            
            groups = []
            for i in range(num_groups):
                group = Group(name=f"Gruppe {chr(65+i)}", division_id=division.id)
                db.session.add(group)
                groups.append(group)
            db.session.commit()
            
            # Teams gleichmäßig in Gruppen verteilen
            for idx, team in enumerate(created_teams):
                team.group_id = groups[idx % num_groups].id
            db.session.commit()
            
            print(f"🎾 Erstelle {division_name}-Matches mit Ergebnissen...")
            
            # Matches erstellen mit Ergebnissen
            match_counter = 0
            base_time = datetime.now()
            
            for group in groups:
                group_teams = [t for t in created_teams if t.group_id == group.id]
                round_no = 1
                
                # Jedes Team gegen jedes andere Team in der Gruppe
                for i in range(len(group_teams)):
                    for j in range(i + 1, len(group_teams)):
                        t1 = group_teams[i]
                        t2 = group_teams[j]
                        
                        # Abwechselnde Ergebnisse
                        if match_counter % 2 == 0:
                            scores = [(6, 4), (6, 3)]  # Team1 gewinnt
                        else:
                            scores = [(4, 6), (3, 6)]  # Team2 gewinnt
                        
                        match = Match(
                            round_no=round_no,
                            division_id=division.id,
                            team1_id=t1.id,
                            team2_id=t2.id,
                            satz1score1=scores[0][0],
                            satz1score2=scores[0][1],
                            satz2score1=scores[1][0],
                            satz2score2=scores[1][1],
                            satz3score1=None,
                            satz3score2=None,
                            start_time=base_time + timedelta(days=match_counter),
                            court=f"Platz {(match_counter % 4) + 1}",
                            is_ko=False
                        )
                        db.session.add(match)
                        match_counter += 1
                
                db.session.commit()
            
            division_results[division_name] = {
                'division': division,
                'players': all_players,
                'teams': created_teams,
                'groups': groups
            }
        
        # Statistik
        print("\n" + "="*60)
        print("✅ TESTDATEN AUS TEILNEHMERLISTE ERFOLGREICH ERSTELLT")
        print("="*60)
        
        for division_name in sorted(division_results.keys()):
            div_data = division_results[division_name]
            group_matches = Match.query.filter_by(division_id=div_data['division'].id, is_ko=False).count()
            ko_matches = Match.query.filter_by(division_id=div_data['division'].id, is_ko=True).count()
            print(f"""
🏆 {division_name}:
   - Spieler: {len(div_data['players'])}
   - Teams: {len(div_data['teams'])}
   - Gruppen: {len(div_data['groups'])}
   - Gruppenspiele: {group_matches}
   - KO-Spiele: {ko_matches}
""")
        
        print(f"""
🔑 LOGIN:
   - Benutzername: admin
   - Passwort: admin

Alle Teams direkt aus der Liste übernommen! ✓
Alle Gruppenspiele sind bereits mit Ergebnissen eingetragen! ✓
        """)


def parse_excel_tcw(excel_path):
    """
    Liest TCW-2025.xlsm und gibt strukturierte Turnierdaten zurück.
    Gibt (divisions_data, all_teams_by_surname) zurück.

    divisions_data = {
      'Herren': {
        'groups': {
          'Gruppe A': {'teams': [...], 'matches': [{'team1':..,'team2':..,'score1':..,'score2':..}]}
        },
        'ko': {
          '1-4': {'hf1': ..., 'hf2': ..., 'platz3': ..., 'finale': ...},
          '5-8': {...}
        }
      },
      ...
    }
    all_teams_by_surname = {surname_key: [player_dict, ...]}
    """
    try:
        import openpyxl
    except ImportError:
        print("⚠️  openpyxl nicht installiert. Bitte: pip install openpyxl")
        return None, {}

    print(f"📖 Lese Excel-Datei: {excel_path}")
    import warnings
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="Data Validation extension is not supported")
        wb = openpyxl.load_workbook(excel_path, data_only=True, keep_vba=False)

    # --- Schritt 1: Teilnehmer-Sheet einlesen ---
    ws_tn = wb['Teilnehmer']
    all_teams_by_surname = {}  # {surname_key: [player_dict, ...]}
    division_teams_raw = {}    # {division_name: [[player_dict,...], ...]}

    for i, row in enumerate(ws_tn.iter_rows(values_only=True)):
        r = list(row)
        if i < 3 or r[0] not in ('Damen', 'Herren'):
            continue
        div_name = str(r[1]).strip() if r[1] else str(r[0])
        phone = str(r[2] or '')
        players = []
        for pi in range(3):
            ln = r[3 + pi * 4] if 3 + pi * 4 < len(r) else None
            fn = r[4 + pi * 4] if 4 + pi * 4 < len(r) else None
            by = r[5 + pi * 4] if 5 + pi * 4 < len(r) else None
            cl = r[6 + pi * 4] if 6 + pi * 4 < len(r) else None
            if not ln or not fn:
                continue
            by = int(by) if isinstance(by, (int, float)) else None
            players.append({
                'last_name': str(ln).strip(),
                'first_name': str(fn).strip(),
                'birth_year': by,
                'club': str(cl).strip() if cl else None,
                'phone': phone,
            })
        if len(players) >= 2:
            surname_key = ' / '.join(p['last_name'] for p in players)
            all_teams_by_surname[surname_key] = players
            if div_name not in division_teams_raw:
                division_teams_raw[div_name] = []
            division_teams_raw[div_name].append(players)

    # --- Schritt 2: Gruppen-Sheets einlesen ---
    GROUP_SHEET_CFG = [
        ('Herren-A',      'Herren',      'Gruppe A', 4),
        ('Herren-B',      'Herren',      'Gruppe B', 4),
        ('Herren jung-A', 'Herren jung', 'Gruppe A', 3),
        ('Herren jung-B', 'Herren jung', 'Gruppe B', 3),
        ('Herren jung-C', 'Herren jung', 'Gruppe C', 3),
        ('Herren jung-D', 'Herren jung', 'Gruppe D', 3),
        ('Damen jung-A',  'Damen jung',  'Gruppe A', 4),
        ('Damen jung-B',  'Damen jung',  'Gruppe B', 3),
        ('Damen jung-C',  'Damen jung',  'Gruppe C', 3),
        ('Damen jung-D',  'Damen jung',  'Gruppe D', 3),
    ]
    # Rundenreihenfolge für Round-Robin (0-basierte Team-Indizes)
    RR_ORDER = {
        4: [(0, 1), (2, 3), (0, 2), (1, 3), (0, 3), (1, 2)],
        3: [(0, 1), (0, 2), (1, 2)],
    }

    divisions_data = {}

    for sheet_name, div_name, grp_name, n_teams in GROUP_SHEET_CFG:
        if sheet_name not in wb.sheetnames:
            continue
        if div_name not in divisions_data:
            divisions_data[div_name] = {'groups': {}, 'ko': {}}

        ws = wb[sheet_name]
        rows = [list(r) for r in ws.iter_rows(values_only=True)]

        # Team-Namen aus Teilnehmer-Zeilen
        teams_in_group = []
        for r in rows:
            if len(r) > 11 and r[10] and str(r[10]).startswith('Teilnehmer') and r[11]:
                teams_in_group.append(str(r[11]).strip())

        # Spielergebnisse: Spalten je nach Gruppengroesse
        is_3team = (n_teams == 3)
        score_col = 32 if is_3team else 35
        ref_col = 31 if is_3team else 34

        raw_pairs = []
        for r in rows:
            if len(r) > score_col and r[score_col] is not None and isinstance(r[score_col], (int, float)):
                ref_val = r[ref_col] if len(r) > ref_col else None
                raw_pairs.append((ref_val, int(r[score_col])))

        matches = []
        pair_order = RR_ORDER.get(n_teams, [])
        for idx in range(0, len(raw_pairs) - 1, 2):
            p1, p2 = raw_pairs[idx], raw_pairs[idx + 1]
            t1 = p1[0] if p1[0] and not str(p1[0]).startswith('=') else None
            t2 = p2[0] if p2[0] and not str(p2[0]).startswith('=') else None
            if not t1 or not t2:
                mi = idx // 2
                if mi < len(pair_order):
                    ia, ib = pair_order[mi]
                    t1 = teams_in_group[ia] if ia < len(teams_in_group) else None
                    t2 = teams_in_group[ib] if ib < len(teams_in_group) else None
            matches.append({'team1': t1, 'team2': t2, 'score1': p1[1], 'score2': p2[1]})

        divisions_data[div_name]['groups'][grp_name] = {
            'teams': teams_in_group,
            'matches': matches,
        }

    # --- Schritt 3: KO-Sheets einlesen ---
    def _val(row, col):
        return row[col] if len(row) > col and isinstance(row[col], (int, float)) else None

    def _name(row, col):
        v = row[col] if len(row) > col else None
        return str(v).strip() if v and not str(v).startswith('=') else None

    def parse_4team_ko(rows):
        """4-Team-KO-Bracket: HF1, HF2, Platz3, Finale"""
        ko = {}
        # HF1 (Zeilen 14-15, 0-basiert)
        if len(rows) > 15:
            r1, r2 = rows[14], rows[15]
            t1, t2 = _name(r1, 14), _name(r2, 14)
            if t1 and t2:
                ko['hf1'] = {
                    'team1': t1, 'team2': t2,
                    's1': (_val(r1, 15), _val(r2, 15)),
                    's2': (_val(r1, 16), _val(r2, 16)),
                }
        # HF2 (Zeilen 24-25, 0-basiert)
        if len(rows) > 25:
            r1, r2 = rows[24], rows[25]
            t1, t2 = _name(r1, 14), _name(r2, 14)
            if t1 and t2:
                ko['hf2'] = {
                    'team1': t1, 'team2': t2,
                    's1': (_val(r1, 15), _val(r2, 15)),
                    's2': (_val(r1, 16), _val(r2, 16)),
                }
        # Platz3 + Finale (Zeilen 19-20, 0-basiert; col 7-11 = Platz3, col 21-25 = Finale)
        if len(rows) > 20:
            r1, r2 = rows[19], rows[20]
            t1, t2 = _name(r1, 7), _name(r2, 7)
            if t1 and t2:
                ko['platz3'] = {
                    'team1': t1, 'team2': t2,
                    's1': (_val(r1, 8), _val(r2, 8)),
                    's2': (_val(r1, 9), _val(r2, 9)),
                    's3': (_val(r1, 10), _val(r2, 10)),
                }
            t1f, t2f = _name(r1, 21), _name(r2, 21)
            if t1f and t2f:
                ko['finale'] = {
                    'team1': t1f, 'team2': t2f,
                    's1': (_val(r1, 22), _val(r2, 22)),
                    's2': (_val(r1, 23), _val(r2, 23)),
                }
        return ko

    def parse_8team_ko(rows):
        """8-Team-KO-Bracket: QF (x4), HF (x2), Finale, Platz3"""
        ko = {}
        # QF1 (Zeilen 5-6, col 26-27)
        if len(rows) > 6:
            r1, r2 = rows[5], rows[6]
            t1, t2 = _name(r1, 26), _name(r2, 26)
            if t1 and t2:
                ko['qf1'] = {'team1': t1, 'team2': t2,
                             's1': (_val(r1, 27), _val(r2, 27))}
        # QF2 (Zeilen 11-12, col 26-27)
        if len(rows) > 12:
            r1, r2 = rows[11], rows[12]
            t1, t2 = _name(r1, 26), _name(r2, 26)
            if t1 and t2:
                ko['qf2'] = {'team1': t1, 'team2': t2,
                             's1': (_val(r1, 27), _val(r2, 27))}
        # QF3 (Zeilen 17-18, col 26-27)
        if len(rows) > 18:
            r1, r2 = rows[17], rows[18]
            t1, t2 = _name(r1, 26), _name(r2, 26)
            if t1 and t2:
                ko['qf3'] = {'team1': t1, 'team2': t2,
                             's1': (_val(r1, 27), _val(r2, 27))}
        # QF4 (Zeilen 23-24, col 26-27)
        if len(rows) > 24:
            r1, r2 = rows[23], rows[24]
            t1, t2 = _name(r1, 26), _name(r2, 26)
            if t1 and t2:
                ko['qf4'] = {'team1': t1, 'team2': t2,
                             's1': (_val(r1, 27), _val(r2, 27))}
        # HF1 Gewinner (Zeilen 9-10, col 33-37)
        if len(rows) > 10:
            r1, r2 = rows[9], rows[10]
            t1, t2 = _name(r1, 33), _name(r2, 33)
            if t1 and t2:
                ko['hf1'] = {
                    'team1': t1, 'team2': t2,
                    's1': (_val(r1, 34), _val(r2, 34)),
                    's2': (_val(r1, 35), _val(r2, 35)),
                    's3': (_val(r1, 36), _val(r2, 36)),
                }
        # HF2 Gewinner (Zeilen 19-20, col 33-37)
        if len(rows) > 20:
            r1, r2 = rows[19], rows[20]
            t1, t2 = _name(r1, 33), _name(r2, 33)
            if t1 and t2:
                ko['hf2'] = {
                    'team1': t1, 'team2': t2,
                    's1': (_val(r1, 34), _val(r2, 34)),
                    's2': (_val(r1, 35), _val(r2, 35)),
                    's3': (_val(r1, 36), _val(r2, 36)),
                }
        # Finale (Zeilen 14-15, col 40-44)
        if len(rows) > 15:
            r1, r2 = rows[14], rows[15]
            t1, t2 = _name(r1, 40), _name(r2, 40)
            if t1 and t2:
                ko['finale'] = {
                    'team1': t1, 'team2': t2,
                    's1': (_val(r1, 41), _val(r2, 41)),
                    's2': (_val(r1, 42), _val(r2, 42)),
                    's3': (_val(r1, 43), _val(r2, 43)),
                }
        # Platz 3/4 (Zeilen 23-24, col 40-44)
        if len(rows) > 24:
            r1, r2 = rows[23], rows[24]
            t1, t2 = _name(r1, 40), _name(r2, 40)
            if t1 and t2:
                ko['platz3'] = {
                    'team1': t1, 'team2': t2,
                    's1': (_val(r1, 41), _val(r2, 41)),
                    's2': (_val(r1, 42), _val(r2, 42)),
                    's3': (_val(r1, 43), _val(r2, 43)),
                }
        # Platz5-HF1 (Halbfinale Verlierer 1, Zeilen 9-10, Team bei col 23)
        if len(rows) > 10:
            r1, r2 = rows[9], rows[10]
            t1, t2 = _name(r1, 23), _name(r2, 23)
            if t1 and t2:
                s1_1 = _val(r1, 20) if _val(r1, 20) is not None else _val(r1, 19)
                s1_2 = _val(r2, 20) if _val(r2, 20) is not None else _val(r2, 19)
                ko['platz5_hf1'] = {
                    'team1': t1, 'team2': t2,
                    's1': (s1_1, s1_2),
                    's2': (_val(r1, 21), _val(r2, 21)),
                    's3': (_val(r1, 22), _val(r2, 22)),
                }
        # Platz5-HF2 (Halbfinale Verlierer 2, Zeilen 19-20, Team bei col 23)
        if len(rows) > 20:
            r1, r2 = rows[19], rows[20]
            t1, t2 = _name(r1, 23), _name(r2, 23)
            if t1 and t2:
                s1_1 = _val(r1, 20) if _val(r1, 20) is not None else _val(r1, 19)
                s1_2 = _val(r2, 20) if _val(r2, 20) is not None else _val(r2, 19)
                ko['platz5_hf2'] = {
                    'team1': t1, 'team2': t2,
                    's1': (s1_1, s1_2),
                    's2': (_val(r1, 21), _val(r2, 21)),
                    's3': (_val(r1, 22), _val(r2, 22)),
                }
        # Platz 5/6 (Zeilen 14-15, Team bei col 16, Scores bei col 13-15)
        if len(rows) > 15:
            r1, r2 = rows[14], rows[15]
            t1, t2 = _name(r1, 16), _name(r2, 16)
            if t1 and t2:
                ko['platz56'] = {
                    'team1': t1, 'team2': t2,
                    's1': (_val(r1, 13), _val(r2, 13)),
                    's2': (_val(r1, 14), _val(r2, 14)),
                    's3': (_val(r1, 15), _val(r2, 15)),
                }
        # Platz 7/8 (Zeilen 23-24, Team bei col 16, Scores bei col 13-15)
        if len(rows) > 24:
            r1, r2 = rows[23], rows[24]
            t1, t2 = _name(r1, 16), _name(r2, 16)
            if t1 and t2:
                ko['platz78'] = {
                    'team1': t1, 'team2': t2,
                    's1': (_val(r1, 13), _val(r2, 13)),
                    's2': (_val(r1, 14), _val(r2, 14)),
                    's3': (_val(r1, 15), _val(r2, 15)),
                }
        return ko

    KO_SHEET_CFG = [
        ('Herren-1-4',       'Herren',      '1-4',  4),
        ('Herren-5-8',       'Herren',      '5-8',  4),
        ('Herren-jung-1-8',  'Herren jung', '1-8',  8),
        ('Herren-jung-9-12', 'Herren jung', '9-12', 4),
        ('Damen-jung-1-8',   'Damen jung',  '1-8',  8),
        ('Damen-jung-9-13',  'Damen jung',  '9-13', 4),
    ]
    for sheet_name, div_name, bracket, n in KO_SHEET_CFG:
        if sheet_name not in wb.sheetnames or div_name not in divisions_data:
            continue
        ws = wb[sheet_name]
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        if n == 4:
            divisions_data[div_name]['ko'][bracket] = parse_4team_ko(rows)
        elif n == 8:
            divisions_data[div_name]['ko'][bracket] = parse_8team_ko(rows)

    # --- Schritt 4: Plate-Sheets (9-12 / 9-13) als Round-Robin einlesen ---
    PLATE_SHEET_CFG = [
        ('Herren-jung-9-12', 'Herren jung', 35, 34),  # score_col, ref_col
        ('Damen-jung-9-13',  'Damen jung',  38, 37),
    ]
    for sheet_name, div_name, score_col, ref_col in PLATE_SHEET_CFG:
        if sheet_name not in wb.sheetnames or div_name not in divisions_data:
            continue
        ws_p = wb[sheet_name]
        rows_p = [list(r) for r in ws_p.iter_rows(values_only=True)]
        raw_pairs = []
        for r in rows_p:
            if len(r) > score_col and r[score_col] is not None and isinstance(r[score_col], (int, float)):
                ref_val = r[ref_col] if len(r) > ref_col else None
                if ref_val and not str(ref_val).startswith('='):
                    raw_pairs.append((str(ref_val).strip(), int(r[score_col])))
        matches_p = []
        for idx in range(0, len(raw_pairs) - 1, 2):
            p1, p2 = raw_pairs[idx], raw_pairs[idx + 1]
            matches_p.append({'team1': p1[0], 'team2': p2[0], 'score1': p1[1], 'score2': p2[1]})
        if matches_p:
            divisions_data[div_name]['plate_rr'] = {'matches': matches_p}

    return divisions_data, all_teams_by_surname


def create_test_data_from_excel(stage='ko'):
    """
    Erstelle Testdaten aus TCW-2025.xlsm in der gewünschten Turnierstufe.

    stage='registered' : Spieler + Teams angelegt, keine Gruppen, kein Spielplan
    stage='scheduled'  : + Gruppen + Spielplan ohne Ergebnisse
    stage='prelim'     : + Gruppenspiele mit echten Ergebnissen
    stage='ko'         : + KO-Runde mit echten Ergebnissen (vollständig)
    """
    excel_path = EXCEL
    if not os.path.exists(excel_path):
        print(f"❌ Excel-Datei nicht gefunden: {excel_path}")
        return False

    print("=" * 60)
    print("📊 ERSTELLE TESTDATEN AUS TCW-2025.xlsm")
    print("=" * 60)

    divisions_data, all_teams_by_surname = parse_excel_tcw(excel_path)
    if not divisions_data:
        print("❌ Keine Daten aus Excel geladen!")
        return False

    app = create_app()
    with app.app_context():
        print("🔄 Lösche alte Daten...")
        leere_datenbank()

        from tennis.models import Setting
        import json as _json
        from datetime import date as _date, timedelta as _td
        _today = _date.today()
        _thu_offset = (3 - _today.weekday()) % 7 or 7
        _thu = _today + _td(days=_thu_offset)
        _fri, _sat, _sun = _thu + _td(1), _thu + _td(2), _thu + _td(3)
        _day_times = _json.dumps([
            {"date": _thu.strftime("%Y-%m-%d"), "start": "16:00", "end": "21:00"},
            {"date": _fri.strftime("%Y-%m-%d"), "start": "16:00", "end": "21:00"},
            {"date": _sat.strftime("%Y-%m-%d"), "start": "10:00", "end": "21:00"},
            {"date": _sun.strftime("%Y-%m-%d"), "start": "10:00", "end": "18:00"},
        ])
        Setting.query.delete()
        db.session.add(Setting(key="swiss_enabled", value="false"))
        db.session.add(Setting(key="ko_enabled", value="true"))
        db.session.add(Setting(key="tournament_name", value="TC Wiehltal-Cup 2025"))
        db.session.add(Setting(key="welcome_text", value="Das legendäre Doppelturnier in Oberberg!"))
        db.session.add(Setting(key="tournament_start_date", value=_thu.strftime("%Y-%m-%d")))
        db.session.add(Setting(key="tournament_end_date", value=_sun.strftime("%Y-%m-%d")))
        db.session.add(Setting(key="tournament_daily_start_time", value="16:00"))
        db.session.add(Setting(key="tournament_daily_end_time", value="21:00"))
        db.session.add(Setting(key="tournament_day_times", value=_day_times))
        db.session.commit()

        create_admin_user()

        DIV_CFG = {
            "Damen jung": {"color": "#FFB6C1", "min_age": 70, "discipline": "Damen Doppel"},
            "Herren jung": {"color": "#1E90FF", "min_age": 85, "discipline": "Herren Doppel"},
            "Herren":      {"color": "#00B050", "min_age": 100, "discipline": "Herren Doppel"},
        }

        for div_name, div_info in divisions_data.items():
            cfg = DIV_CFG.get(div_name, {})
            print(f"\n👥 Division: {div_name}")

            division = Division(
                name=div_name,
                color=cfg.get("color", "#26c6da"),
                minimum_team_age=cfg.get("min_age", 0),
                scoring_format="long_to_9",
                discipline=cfg.get("discipline"),
            )
            db.session.add(division)
            db.session.commit()

            # --- Spieler und Teams erstellen ---
            team_obj_map = {}  # {surname_key: Team}
            all_players = []
            created_players_map = {}  # {hash: Player}

            for grp_name, grp_data in div_info['groups'].items():
                for surname_key in grp_data['teams']:
                    if surname_key in team_obj_map:
                        continue  # bereits erstellt
                    players_data = all_teams_by_surname.get(surname_key)
                    if not players_data:
                        # Fuzzy-Fallback: Nachname-Varianten normalisieren (z.B. "Ruthard" vs "Ruthardt")
                        norm_key = surname_key.lower().replace('dt', 'd').replace('th', 't')
                        for k, v in all_teams_by_surname.items():
                            if k.lower().replace('dt', 'd').replace('th', 't') == norm_key:
                                players_data = v
                                print(f"  ℹ️  Team '{surname_key}' via Fuzzy-Match → '{k}'")
                                break
                    if not players_data:
                        print(f"  ⚠️  Team '{surname_key}' nicht in Teilnehmerliste gefunden")
                        continue

                    team_player_objs = []
                    for pd in players_data[:3]:
                        phash = f"{pd['last_name']}_{pd['first_name']}_{pd['birth_year']}"
                        if phash in created_players_map:
                            team_player_objs.append(created_players_map[phash])
                        else:
                            by = pd.get('birth_year') or generate_birth_year()
                            player = Player(
                                first_name=pd['first_name'],
                                last_name=pd['last_name'],
                                fee=25.0,
                                division_id=None,
                                birth_year=by,
                                gender=geschlecht(div_name),
                                club_name=pd.get('club') or None,
                                mobile_phone=pd.get('phone') or None,
                            )
                            db.session.add(player)
                            db.session.flush()
                            all_players.append(player)
                            team_player_objs.append(player)
                            created_players_map[phash] = player

                    db.session.commit()
                    if len(team_player_objs) >= 2:
                        team = Team(
                            name=surname_key,
                            division_id=division.id,
                            player1_id=team_player_objs[0].id,
                            player2_id=team_player_objs[1].id,
                            player3_id=team_player_objs[2].id if len(team_player_objs) > 2 else None,
                        )
                        db.session.add(team)
                        db.session.flush()
                        team_obj_map[surname_key] = team

            db.session.commit()

            # Participations
            for player in all_players:
                db.session.add(Participation(player_id=player.id, division_id=division.id, status="active"))
            db.session.commit()

            print(f"  ✓ {len(all_players)} Spieler, {len(team_obj_map)} Teams erstellt")

            if stage == 'registered':
                print(f"  ✓ Stufe 'registered': kein Spielplan angelegt")
                continue

            # --- Gruppen erstellen und Teams zuordnen ---
            group_obj_map = {}  # {grp_name: Group}
            for grp_name in div_info['groups']:
                grp = Group(name=grp_name, division_id=division.id)
                db.session.add(grp)
                db.session.flush()
                group_obj_map[grp_name] = grp

            for grp_name, grp_data in div_info['groups'].items():
                grp_obj = group_obj_map[grp_name]
                for surname_key in grp_data['teams']:
                    team_obj = team_obj_map.get(surname_key)
                    if team_obj:
                        team_obj.group_id = grp_obj.id

            db.session.commit()
            print(f"  ✓ {len(group_obj_map)} Gruppen erstellt")

            # --- Gruppenspiele (mit oder ohne Ergebnisse je nach Stufe) ---
            with_results = stage in ('prelim', 'ko')
            match_count = 0
            base_time = datetime.now()
            for grp_name, grp_data in div_info['groups'].items():
                for mi, m in enumerate(grp_data['matches']):
                    t1_obj = team_obj_map.get(m['team1'])
                    t2_obj = team_obj_map.get(m['team2'])
                    if not t1_obj or not t2_obj:
                        continue
                    match = Match(
                        round_no=1,
                        division_id=division.id,
                        team1_id=t1_obj.id,
                        team2_id=t2_obj.id,
                        satz1score1=m['score1'] if with_results else None,
                        satz1score2=m['score2'] if with_results else None,
                        satz2score1=None, satz2score2=None,
                        satz3score1=None, satz3score2=None,
                        start_time=base_time + timedelta(hours=match_count),
                        court=f"Platz {(match_count % 4) + 1}",
                        is_ko=False,
                    )
                    db.session.add(match)
                    match_count += 1
            db.session.commit()
            result_label = "mit Ergebnissen" if with_results else "ohne Ergebnisse"
            print(f"  ✓ {match_count} Gruppenspiele {result_label}")

            if stage in ('scheduled', 'prelim'):
                print(f"  ✓ Stufe '{stage}': keine KO-Runde angelegt")
                continue

            # --- KO-Matches erstellen ---
            ko_count = 0
            ko_base = datetime.now() + timedelta(days=2)

            def make_ko_match(t1_key, t2_key, round_no, label, s1, s2=None, s3=None, day_offset=0, hour=10):
                nonlocal ko_count
                t1 = team_obj_map.get(t1_key)
                t2 = team_obj_map.get(t2_key)
                if not t1 or not t2:
                    return None
                m = Match(
                    round_no=round_no,
                    division_id=division.id,
                    team1_id=t1.id,
                    team2_id=t2.id,
                    round_label=label,
                    satz1score1=s1[0] if s1 else None, satz1score2=s1[1] if s1 else None,
                    satz2score1=s2[0] if s2 else None, satz2score2=s2[1] if s2 else None,
                    satz3score1=s3[0] if s3 else None, satz3score2=s3[1] if s3 else None,
                    start_time=ko_base + timedelta(days=day_offset, hours=hour),
                    court=f"Platz {(ko_count % 4) + 1}",
                    is_ko=True,
                )
                db.session.add(m)
                ko_count += 1
                return m

            # Round-Nummer-Mapping je Bracket:
            # "1-4" / "1-8": Hauptbracket – VF=100, HF=101, Finale=102, Platz3=103
            # "5-8": Verlierer-Bracket – Platz5-HF1=106, Platz5-HF2=107, Platz5=104, Platz7=105
            # "9-12"/"9-13": Gruppenphase für Plätze 9+ → wird über plate34 generiert (kein is_ko)
            BRACKET_ROUND_MAP = {
                '1-4': {'qf': 100, 'hf1': 101, 'hf2': 101, 'finale': 102, 'platz3': 103},
                '1-8': {'qf': 100, 'hf1': 101, 'hf2': 101, 'finale': 102, 'platz3': 103,
                        'platz5_hf1': 106, 'platz5_hf2': 107, 'platz56': 104, 'platz78': 105},
                '5-8': {'qf': None, 'hf1': 106, 'hf2': 107, 'finale': 104, 'platz3': 105},
            }

            for bracket, ko_data in div_info.get('ko', {}).items():
                # 9-12 / 9-13: Gruppenphase wird nach KO-Erstellung separat generiert
                if bracket in ('9-12', '9-13'):
                    continue

                rmap = BRACKET_ROUND_MAP.get(bracket)
                if not rmap:
                    continue  # Unbekanntes Bracket überspringen

                hf1 = ko_data.get('hf1')
                hf2 = ko_data.get('hf2')
                qf1 = ko_data.get('qf1')
                qf2 = ko_data.get('qf2')
                qf3 = ko_data.get('qf3')
                qf4 = ko_data.get('qf4')
                qf_rno = rmap.get('qf')

                if qf_rno and qf1:
                    make_ko_match(qf1['team1'], qf1['team2'], qf_rno,
                                  f"Viertelfinale 1 ({bracket})", qf1.get('s1'), day_offset=0)
                if qf_rno and qf2:
                    make_ko_match(qf2['team1'], qf2['team2'], qf_rno,
                                  f"Viertelfinale 2 ({bracket})", qf2.get('s1'), day_offset=0, hour=12)
                if qf_rno and qf3:
                    make_ko_match(qf3['team1'], qf3['team2'], qf_rno,
                                  f"Viertelfinale 3 ({bracket})", qf3.get('s1'), day_offset=0, hour=14)
                if qf_rno and qf4:
                    make_ko_match(qf4['team1'], qf4['team2'], qf_rno,
                                  f"Viertelfinale 4 ({bracket})", qf4.get('s1'), day_offset=0, hour=16)

                if hf1:
                    make_ko_match(hf1['team1'], hf1['team2'], rmap['hf1'],
                                  f"Halbfinale 1 ({bracket})",
                                  hf1.get('s1'), hf1.get('s2'), hf1.get('s3'), day_offset=1)
                if hf2:
                    make_ko_match(hf2['team1'], hf2['team2'], rmap['hf2'],
                                  f"Halbfinale 2 ({bracket})",
                                  hf2.get('s1'), hf2.get('s2'), hf2.get('s3'), day_offset=1, hour=12)

                platz3 = ko_data.get('platz3')
                if platz3:
                    make_ko_match(platz3['team1'], platz3['team2'], rmap['platz3'],
                                  f"Spiel um Platz 3 ({bracket})",
                                  platz3.get('s1'), platz3.get('s2'), platz3.get('s3'),
                                  day_offset=2)
                finale = ko_data.get('finale')
                if finale:
                    make_ko_match(finale['team1'], finale['team2'], rmap['finale'],
                                  f"Finale ({bracket})",
                                  finale.get('s1'), finale.get('s2'), finale.get('s3'),
                                  day_offset=2, hour=14)
                platz5_hf1 = ko_data.get('platz5_hf1')
                if platz5_hf1 and rmap.get('platz5_hf1'):
                    make_ko_match(platz5_hf1['team1'], platz5_hf1['team2'], rmap['platz5_hf1'],
                                  f"Platz5-HF1 ({bracket})",
                                  platz5_hf1.get('s1'), platz5_hf1.get('s2'), platz5_hf1.get('s3'),
                                  day_offset=1, hour=11)
                platz5_hf2 = ko_data.get('platz5_hf2')
                if platz5_hf2 and rmap.get('platz5_hf2'):
                    make_ko_match(platz5_hf2['team1'], platz5_hf2['team2'], rmap['platz5_hf2'],
                                  f"Platz5-HF2 ({bracket})",
                                  platz5_hf2.get('s1'), platz5_hf2.get('s2'), platz5_hf2.get('s3'),
                                  day_offset=1, hour=11)
                platz56 = ko_data.get('platz56')
                if platz56 and rmap.get('platz56'):
                    make_ko_match(platz56['team1'], platz56['team2'], rmap['platz56'],
                                  f"Spiel um Platz 5/6 ({bracket})",
                                  platz56.get('s1'), platz56.get('s2'), platz56.get('s3'),
                                  day_offset=2, hour=12)
                platz78 = ko_data.get('platz78')
                if platz78 and rmap.get('platz78'):
                    make_ko_match(platz78['team1'], platz78['team2'], rmap['platz78'],
                                  f"Spiel um Platz 7/8 ({bracket})",
                                  platz78.get('s1'), platz78.get('s2'), platz78.get('s3'),
                                  day_offset=2, hour=10)

            db.session.commit()
            if ko_count:
                print(f"  ✓ {ko_count} KO-Spiele mit echten Ergebnissen")


            # --- Gruppenphase Plätze 9-12 generieren ---
            plate_rr = div_info.get('plate_rr')
            if plate_rr and plate_rr.get('matches'):
                # Direkt aus Excel-Daten mit echten Ergebnissen
                base_time_p = datetime.now() + timedelta(days=3)
                plate_count = 0
                for mi, m in enumerate(plate_rr['matches']):
                    t1_obj = team_obj_map.get(m['team1'])
                    t2_obj = team_obj_map.get(m['team2'])
                    if not t1_obj or not t2_obj:
                        print(f"  ⚠️  Plate-Match Team nicht gefunden: '{m['team1']}' vs '{m['team2']}'")
                        continue
                    db.session.add(Match(
                        round_no=211 + mi,
                        division_id=division.id,
                        team1_id=t1_obj.id,
                        team2_id=t2_obj.id,
                        satz1score1=m['score1'], satz1score2=m['score2'],
                        is_ko=False,
                        round_label=f"Gruppenphase 9-12, Match {mi + 1}",
                        start_time=base_time_p + timedelta(hours=mi),
                    ))
                    plate_count += 1
                db.session.commit()
                print(f"  ✓ Gruppenphase Plätze 9-12 angelegt ({plate_count} Spiele mit Ergebnissen)")
            else:
                # Fallback: algorithmische Generierung ohne Ergebnisse
                has_empty_9xx = any(
                    bracket in ('9-12', '9-13') and not any(
                        ko_data.get(k) for k in ('qf1', 'qf2', 'hf1', 'hf2', 'finale', 'platz3')
                    )
                    for bracket, ko_data in div_info.get('ko', {}).items()
                )
                if has_empty_9xx:
                    ko_per_group = division.ko_per_group or 2
                    groups_db = Group.query.filter_by(division_id=division.id).all()
                    from tennis.planung.spieltermine import round_robin_pairs
                    from tennis.wertung.tabellen import compute_standings
                    all_standings = compute_standings(division_id=division.id)
                    standings_map = {row.team_id: row for row in all_standings}
                    plate_team_ids = []
                    for grp in sorted(groups_db, key=lambda g: g.name):
                        grp_teams = Team.query.filter_by(group_id=grp.id).all()
                        grp_ranked = sorted(
                            grp_teams,
                            key=lambda t: (
                                -(standings_map[t.id].points if t.id in standings_map else 0),
                                -(standings_map[t.id].set_diff if t.id in standings_map else 0),
                            )
                        )
                        for t in grp_ranked[ko_per_group:]:
                            plate_team_ids.append(t.id)
                    if len(plate_team_ids) >= 2:
                        base_time_p = datetime.now() + timedelta(days=3)
                        pairings_list = list(round_robin_pairs(plate_team_ids))
                        for rnd, pairings in enumerate(pairings_list, start=1):
                            for t1_id, t2_id in pairings:
                                db.session.add(Match(
                                    round_no=210 + rnd,
                                    division_id=division.id,
                                    team1_id=t1_id,
                                    team2_id=t2_id,
                                    is_ko=False,
                                    round_label=f"Gruppenphase 9-12, Runde {rnd}",
                                    start_time=base_time_p + timedelta(hours=rnd * 2),
                                ))
                        db.session.commit()
                        print(f"  ✓ Gruppenphase Plätze 9-12 angelegt ({len(plate_team_ids)} Teams, keine Ergebnisse)")

        # Statistik
        print("\n" + "=" * 60)
        print("✅ TESTDATEN AUS TCW-2025.xlsm ERFOLGREICH ERSTELLT")
        print("=" * 60)
        for div_name, div_info in divisions_data.items():
            div = Division.query.filter_by(name=div_name).first()
            if not div:
                continue
            grp_cnt = Match.query.filter_by(division_id=div.id, is_ko=False).count()
            ko_cnt = Match.query.filter_by(division_id=div.id, is_ko=True).count()
            team_cnt = Team.query.filter_by(division_id=div.id).count()
            print(f"\n  {div_name}: {team_cnt} Teams, {grp_cnt} Gruppenspiele, {ko_cnt} KO-Spiele")
        print(f"""
🔑 LOGIN:
   - Benutzername: admin
   - Passwort: admin

Echte Ergebnisse aus TCW-2025.xlsm übernommen! ✓
        """)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Erstelle Testdaten aus TCW-2025.xlsm",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Stufen (bauen aufeinander auf):
  --registered   Nur Teams angemeldet (Spieler + Teams, kein Spielplan)
  --scheduled    Spielplan ausgelost  (Gruppen + Matches ohne Ergebnisse)
  --prelim       Vorrunde erfasst     (Gruppenspiele mit Ergebnissen)
  --ko           KO-Runde erfasst     (vollständig inkl. KO-Matches) [Default]

Beispiele:
  python scripts/create_test_data.py --registered
  python scripts/create_test_data.py --scheduled
  python scripts/create_test_data.py --prelim
  python scripts/create_test_data.py --ko
  python scripts/create_test_data.py            # Default: --ko
        """
    )

    parser.add_argument('--registered', action='store_true',
                        help='Nur Teams angemeldet, kein Spielplan')
    parser.add_argument('--scheduled',  action='store_true',
                        help='Spielplan ausgelost, keine Ergebnisse')
    parser.add_argument('--prelim',     action='store_true',
                        help='Vorrunde mit Ergebnissen, keine KO-Runde')
    parser.add_argument('--ko',         action='store_true',
                        help='Vollständig inkl. KO-Runde [Default]')

    parser.add_argument('--tn', nargs='?', const=BEISPIEL_CSV, metavar='DATEI',
                        help='Teilnehmerliste als CSV (ohne DATEI: Beispieldaten)')

    args = parser.parse_args()

    if args.tn:
        create_test_data_from_tn(args.tn)
        sys.exit(0)

    if args.registered:
        stage = 'registered'
    elif args.scheduled:
        stage = 'scheduled'
    elif args.prelim:
        stage = 'prelim'
    else:
        stage = 'ko'

    excel_path = EXCEL
    if not os.path.exists(excel_path):
        print(f"❌ TCW-2025.xlsm nicht gefunden: {excel_path}")
        sys.exit(1)

    try:
        create_test_data_from_excel(stage=stage)
    except Exception as e:
        print(f"❌ Fehler: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
