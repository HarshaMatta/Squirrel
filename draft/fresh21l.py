"""Blind synthetic fixture draft for Sprint 21l (Phase II development research)."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter


def _hid(case_index: int, pos: int) -> str:
    return hashlib.sha256(f"fresh21l/{case_index}/{pos}".encode("utf-8")).hexdigest()[:16]


def _normalize_text(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def _build_case(
    index: int,
    kind: str,
    family: str,
    question: str,
    fields: dict[str, str],
    texts: list[str],
    gold_indices: list[int],
) -> dict:
    heads = {_hid(index, pos): text for pos, text in enumerate(texts)}
    ids = list(heads.keys())
    return {
        "kind": kind,
        "family": family,
        "question": question,
        "fields": dict(fields),
        "heads": heads,
        "baseline": ids[:8],
        "gold": [ids[g] for g in gold_indices],
    }


def cases() -> list[dict]:
    """Return 24 blind synthetic engineering cases for Sprint 21l."""
    specs = [
        # --- natural: int (cases 0..3) ---
        dict(
            kind="natural",
            family="tide_station_datum",
            question="For marine tide station Kestrel-4, what reporting code is assigned and how many centimeters is the tidal swing during spring tides?",
            fields={"station_code": "str", "spring_range_cm": "int"},
            texts=[
                "Kestrel-4 station_code = KS04 (active coastal buoy telemetry profile).",
                "Harbor survey team cleared barnacles from the stilling well cap at Pier Nine on Tuesday morning.",
                "Cormorant-2 tide station shifts two hundred eighty centimeters between low water and high crest during spring tides.",
                "Before the 2022 jetty dredge, Kestrel-4 recorded a retired tidal span of 265 centimeters that no longer applies.",
                "Two separate review results confirmed that the ambient shelter humidity level stayed within normal bounds.",
                "Regional bathymetry charts for the outer sound were refreshed after the winter storm surge.",
                "Cormorant-2 uses telemetry code CM02 and broadcasts hourly barometric readings.",
                "Standby battery enclosure on the north breakwater shed passed routine load drop inspection.",
                "Crew replaced a corroded nylon lanyard on the backup staff gauge ladder near Kestrel-4.",
                "During peak spring tides at Kestrel-4, water swings three hundred forty centimeters between the low trough and the high crest.",
                "Archival buoy manifest from 2018 listed Kestrel-4 with temporary harbor identifier KS00 before commissioning.",
            ],
            gold_indices=[0, 9],
        ),
        dict(
            kind="natural",
            family="alpine_mast_clearance",
            question="For alpine weather mast Ridgepole North, which anemometer bus is configured and how many watts power its boom anti-frost heater?",
            fields={"anemometer_bus": "str", "heater_cutin_watts": "int"},
            texts=[
                "Cold-weather ridge winterization relies on lithium-iron-phosphate packs rated to minus forty Celsius.",
                "One calibration result noted that the mast battery enclosure value remained steady overnight.",
                "Ridgepole South draws seventy-two watts whenever its crossarm de-icing loop switches on during sleet events.",
                "Ridgepole North anemometer_bus = CAN-B2 for high-elevation wind cup telemetry.",
                "An obsolete draft manual from winter 2021 listed sixty watts for the warming circuit on Ridgepole North, but that coil was never installed.",
                "Col Saddle weather pole was lowered by helicopter for guy-wire tension adjustment last month.",
                "Ice accretion cameras at the upper saddle capture still frames every thirty minutes during storms.",
                "Snowpack depth acoustic transponder mounted beside Ridgepole North returned clean echoes after dusting.",
                "Technician logged a torn weather-boot seam on the spare junction box door at base camp.",
                "Ridgepole South anemometer_bus = CAN-A1 with redundant serial fallback.",
                "Once rime frost builds up on Ridgepole North, the mast engages its boom warming circuit at forty-eight watts to keep the cups spinning freely.",
                "Legacy radio repeater shelf below the masthead was decommissioned after fiber backhaul arrived.",
            ],
            gold_indices=[3, 10],
        ),
        dict(
            kind="natural",
            family="glycol_chiller_charge",
            question="For brewery glycol chiller Vesper Loop, what coolant grade is specified and how many liters fit inside the filled jacketed circuit?",
            fields={"coolant_grade": "str", "loop_capacity_liters": "int"},
            texts=[
                "Hearth Loop carries 360 liters through its insulated trunk lines serving the lager conditioning tanks.",
                "Two operators verified the control room pressure setting after flushing the sight glass.",
                "Vesper Loop does not hold 510 liters; that figure referred to an unbuilt cellar extension canceled in autumn.",
                "Cellar floor drains near tank row four were cleared during the Wednesday sanitation shutdown.",
                "Insulation jackets on the outdoor header elbows were re-taped against summer condensation.",
                "Vesper Loop coolant_grade = Propylene-35 (food-grade inhibited blend).",
                "Hearth Loop coolant_grade = Propylene-30 with annual refractometer audits.",
                "Boiler feedwater softener salt bin was topped up before morning mash-in began.",
                "Filled to the expansion sight mark, the jacketed circuit serving Vesper Loop holds 420 liters of blended glycol before the header valve closes.",
                "A former brewer's notebook from 2020 estimated 395 liters on Vesper Loop prior to adding tank seven.",
            ],
            gold_indices=[5, 8],
        ),
        dict(
            kind="natural",
            family="deck_proofer_dwell",
            question="For bakery deck proofer Alderbay P2, which steam valve identifier is installed and how many minutes do artisan boule trays stay inside?",
            fields={"steam_valve_id": "str", "proofing_duration_min": "int"},
            texts=[
                "Baguette racks staged inside Alderbay P1 stay warm for twenty-eight minutes before the deck loader arrives.",
                "Historical winter schedules kept loaves inside Alderbay P2 for fifty-five minutes, though that timetable was retired after the flour blend changed.",
                "One night-shift log reported a clean humidity level check with no condensation on the upper glass.",
                "Alderbay P1 steam_valve_id = SV-11A with brass manual bypass.",
                "Flour silo vibrator motors tripped once during Monday delivery unloading and were reset.",
                "Caster locks on the cooling sheet carts were degreased and inspected during deep clean.",
                "Proofing room floor tiles received anti-slip grit re-coating over the holiday weekend.",
                "Alderbay P2 steam_valve_id = SV-22C installed on the upper manifold.",
                "Night baker swapped a worn silicone door wipe on the dough divider chute.",
                "Alderbay P3 remains crated in the annex pending electrical rough-in.",
                "Sanitation team descaled the distilled water header supplying both cabinet pans.",
                "Artisan boule trays pushed into Alderbay P2 remain inside the humid cabinet for forty-two minutes prior to scoring and transfer.",
            ],
            gold_indices=[7, 11],
        ),
        # --- natural: str (cases 4..7) ---
        dict(
            kind="natural",
            family="debarker_knife_alloy",
            question="For sawmill debarker Timberline B7, which feed conveyor tag feeds logs into it and what material is brazed onto its cutter tips?",
            fields={"feed_conveyor_tag": "str", "cutter_tip_material": "str"},
            texts=[
                "High-speed cobalt blades remain standard across the rotating ring assembly inside Timberline B3.",
                "Timberline B7 feed_conveyor_tag = FC-702 on the north infeed deck.",
                "Earlier rebuilds mounted Timberline B7 with tool steel inserts, which dulled too quickly in frozen spruce and were phased out.",
                "Two inspection results confirmed that the drum grease level stayed just above the lower collar.",
                "Bark hog chute liners near yard bay three were rotated after sixty operating hours.",
                "Timberline B3 feed_conveyor_tag = FC-301 with variable frequency soft start.",
                "Log scanner photo-eyes were wiped clean of pitch mist following Tuesday's rain.",
                "Spare rubber hold-down tires arrived on a pallet and were racked behind the planer shed.",
                "Hydraulic accumulator pre-charge tags on the auxiliary carriage were signed off for quarter four.",
                "All six barking arms fitted onto Timberline B7 are brazed with tungsten carbide so wet Douglas fir knots chip away cleanly.",
                "Yard crew tightened loose fender bolts on the chip bin auger housing.",
            ],
            gold_indices=[1, 9],
        ),
        dict(
            kind="natural",
            family="fertigation_acid_line",
            question="For greenhouse fertigation skid Solstice Skid-C, which manifold zone does it serve and which acid is injected to trim pH?",
            fields={"manifold_zone": "str", "dosing_acid_type": "str"},
            texts=[
                "Over in the propagation bay, Solstice Skid-A feeds dilute phosphoric acid into its misting header every morning.",
                "Solstice Skid-C no longer draws nitric acid from the west bulkhead because county storage rules halted its use last spring.",
                "Solstice Skid-C manifold_zone = Zone-East-04 covering heirloom tomato gutters.",
                "One conductivity result logged an acceptable baseline value after purging the backflow screen.",
                "Solstice Skid-A manifold_zone = Zone-North-01 supplying seedling plug benches.",
                "Shade curtain drive cables along bay six were lubricated with dry PTFE spray.",
                "Rainwater cistern float switch alarmed briefly during Saturday's gutter flush.",
                "Stock tank agitator paddles were re-pitched before mixing the calcium nitrate batch.",
                "To trim irrigation pH down toward five point eight, Solstice Skid-C injects food-grade citric acid straight from the amber tote beside the bench.",
                "Discontinued venturi injector drawings from 2021 for Solstice Skid-C still sit in the back binder.",
            ],
            gold_indices=[2, 8],
        ),
        dict(
            kind="natural",
            family="foghorn_diaphone_tone",
            question="For harbor foghorn Breakwater Horn-W, which air compressor feeds it and what musical pitch note does its blast carry?",
            fields={"air_compressor_id": "str", "blast_pitch_note": "str"},
            texts=[
                "Breakwater Horn-E vibrates at D-minor equivalents, giving vessels a clear stereo pair when rounding the inner mole.",
                "Before the diaphragm swap in 2019, Breakwater Horn-W sounded a slightly higher F-sharp tone that carried poorly past the buoy line.",
                "Two acoustic readings listed an unchanged cabinet vibration setting near the rear louvre.",
                "Harbor master logged a fresh paint coat along the western parapet bollard caps.",
                "Breakwater Horn-W air_compressor_id = AC-W02 inside the granite bunker.",
                "Breakwater Horn-E air_compressor_id = AC-E01 sharing the dry receiver manifold.",
                "Condensate auto-drain bowl on the receiver tank was swabbed clear of salt film.",
                "Maritime notice advised small craft about dive surveys south of Buoy Eleven.",
                "Standby diesel starter battery relay indicator flashed green after the monthly crank test.",
                "Bunker dehumidifier filter pads were swapped before autumn fog season began.",
                "Measured fifty meters seaward of the jetty wall, Breakwater Horn-W emits a steady deep bass signal tuned to B-flat during dense coastal mist.",
            ],
            gold_indices=[4, 10],
        ),
        dict(
            kind="natural",
            family="dome_shutter_seal",
            question="For observatory dome shutter Meridian Vault-2, what drive encoder reference is fitted and what gasket compound seals the upper arch track?",
            fields={"drive_encoder_ref": "str", "weather_gasket_compound": "str"},
            texts=[
                "Meridian Vault-1 relies on chloroprene lip seals fastened under stainless retainer bars along both arch seams.",
                "Silicone cord is never fitted on Meridian Vault-2 because high-altitude UV exposure cracks that extrusion inside two winters.",
                "One maintenance result confirmed that the track lubricant level remained clear of dust.",
                "Azimuth bogie wheels on the east pier were checked for flat spots after wind stow.",
                "Meridian Vault-1 drive_encoder_ref = ENC-V1-884.",
                "De-icing glycol mat along the lower catwalk threshold was verified for continuity.",
                "Meridian Vault-2 drive_encoder_ref = ENC-V2-917 mounted on the upper leaf gear.",
                "Night assistant wiped stray frost off the all-sky cloud camera hemisphere before twilight.",
                "Mirror cover petals opened symmetrically during the pre-run checkout sequence.",
                "Spare limit-switch actuator arms were inventoried in drawer four of the control room.",
                "Old fiberglass weatherstripping on Meridian Vault-2 was stripped away during the 2020 dome refurbishment.",
                "Along the upper arch track of Meridian Vault-2, technicians bonded closed-cell EPDM sponge strips so blowing sleet cannot drift onto the primary mirror cell.",
            ],
            gold_indices=[6, 11],
        ),
        # --- collision (cases 8..11) ---
        dict(
            kind="collision",
            family="ev_depot_feeder_cap",
            question="For EV depot load controller Quarry Bay L2, what is panel_breaker_ref and what is feeder_limit_amps?",
            fields={"panel_breaker_ref": "str", "feeder_limit_amps": "int"},
            texts=[
                "Depot asphalt markings around stalls twelve through twenty were repainted overnight.",
                "Thermal camera sweep showed normal lug temperatures on the transformer secondary bus.",
                "# Quarry Bay L2\npanel_breaker_ref = BRK-L2-400",
                "# Quarry Bay L4\npanel_breaker_ref = BRK-L4-225",
                "Emergency shutoff mushroom button near the guard shack passed weekly pull check.",
                "# Quarry Bay L2 (retired 2023)\nfeeder_limit_amps = 240",
                "Cable retractor springs on dock pedestals were tensioned before winter fleet arrival.",
                "Metering gateway firmware queue remains clear with zero dropped telemetry packets.",
                "# Quarry Bay L4\nfeeder_limit_amps = 180",
                "# Quarry Bay L2\nfeeder_limit_amps = 320",
                "Maintenance crew swept gravel from the stormwater trench beside the switchgear pad.",
            ],
            gold_indices=[2, 9],
        ),
        dict(
            kind="collision",
            family="lift_station_impeller",
            question="For municipal lift station Pinebrook LS-6, what is telemetry_node and what is impeller_profile?",
            fields={"telemetry_node": "str", "impeller_profile": "str"},
            texts=[
                "Odor control carbon canister media is scheduled for replacement in early November.",
                "Wet-well hatch hinges received marine grease during the quarterly safety walk.",
                "[Pinebrook LS-9 sheet]\ntelemetry_node: TN-LS9-02",
                "[Pinebrook LS-6 archived]\nimpeller_profile: single-vane",
                "Backup generator block heater drew steady current during the cold snap.",
                "[Pinebrook LS-6 sheet]\ntelemetry_node: TN-LS6-01",
                "Two visual checks noted acceptable grease trap level at the upstream manhole.",
                "Sump float tether clamps were tightened after minor turbulence chatter.",
                "Bar screen rake timers ran clean across the weekend rainfall peak.",
                "[Pinebrook LS-9 sheet]\nimpeller_profile: semi-open",
                "[Pinebrook LS-6 sheet]\nimpeller_profile: vortex-twin",
                "Perimeter fence padlock was swapped after the county key rotation.",
            ],
            gold_indices=[5, 10],
        ),
        dict(
            kind="collision",
            family="rotator_azimuth_span",
            question="For satellite ground rotator Polaris Dish-3, what is controller_bus and what is azimuth_travel_deg?",
            fields={"controller_bus": "str", "azimuth_travel_deg": "int"},
            texts=[
                "controller_bus for Polaris Dish-3: RS485-Bus3",
                "Radome inflation blower pressure stayed flat during the gust advisory.",
                "controller_bus for Polaris Dish-5: RS485-Bus5",
                "azimuth_travel_deg for Polaris Dish-3 prototype: 350 (decommissioned frame).",
                "Snow-melt ribbon along the southern access stairs was tested prior to frost.",
                "Pass schedule logs show clean horizon mask calibration across three low orbits.",
                "Coaxial rotary joint insertion loss stayed within nominal tolerance.",
                "Ground strap bolts on the pedestal flange were torqued to spec.",
                "azimuth_travel_deg for Polaris Dish-3: 410",
                "azimuth_travel_deg for Polaris Dish-5: 270",
            ],
            gold_indices=[0, 8],
        ),
        dict(
            kind="collision",
            family="dye_vat_liner",
            question="For textile dye vat Indigo Vat-12, what is agitator_drive and what is vessel_lining?",
            fields={"agitator_drive": "str", "vessel_lining": "str"},
            texts=[
                "Steam trap bypass valves on the upper mezzanine were rebuilt last Friday.",
                "Color matching booth bulbs were logged at four hundred operating hours.",
                "Unit = Indigo Vat-08 | agitator_drive = Gearbox-G08",
                "Indigo Vat-12 sheet: vessel_lining: lead-clad (superseded)",
                "Rinse overflow weir screens were scrubbed clear of lint buildup.",
                "Fabric tension dancers along the finishing range held even pull.",
                "Unit = Indigo Vat-12 | agitator_drive = Gearbox-G12",
                "Batch ticket printer ribbon was replaced beside the dyehouse scale.",
                "Unit = Indigo Vat-08 | vessel_lining = PTFE-bond",
                "One pH review result reported normal neutralizing tank level at shift end.",
                "Ventilation hood louvers opened freely during the morning smoke check.",
                "Unit = Indigo Vat-12 | vessel_lining = Hastelloy-C",
            ],
            gold_indices=[6, 11],
        ),
        # --- assigned (cases 12..15) ---
        dict(
            kind="assigned",
            family="centrifuge_bowl_speed",
            question="For centrifuge separator Clearspin C4, what is bearing_kit and what is bowl_rpm_limit?",
            fields={"bearing_kit": "str", "bowl_rpm_limit": "int"},
            texts=[
                "Discharge weir seals were inspected during Friday turnaround.",
                "Clearspin C4 card: bearing_kit = SKF-7312",
                "Clearspin C2 settings: bearing_kit: SKF-7210, bowl_rpm_limit: 5200",
                "Vibration pickup cabling along the base frame was re-loomed away from heat.",
                "Legacy 2019 sheet listed Clearspin C4 bowl speed at 5800 rpm before the rotor upgrade.",
                "Lube oil cooler fins were blown clean with dry shop air.",
                "Floor anchor shims on the separator skid showed zero settling.",
                "Operator log noted one routine turbidity result after startup.",
                "Clearspin C4 card: bowl_rpm_limit = 6400",
                "Spare gasket kits for the inlet hydro-cyclone are stored in bin C-14.",
            ],
            gold_indices=[1, 8],
        ),
        dict(
            kind="assigned",
            family="dimmer_rack_protocol",
            question="For stage DMX dimmer rack Marquee Rack-B, what is rack_location and what is control_protocol?",
            fields={"rack_location": "str", "control_protocol": "str"},
            texts=[
                "Catwalk safety cable tags were refreshed before the autumn musical load-in.",
                "Marquee Rack-A settings: rack_location: FOH-West, control_protocol: Art-Net-4",
                "Chiller airflow baffles in the booth basement were vacuumed free of dust.",
                "Unapproved retrofit memo suggested DMX-512-only mode for Marquee Rack-B.",
                "Marquee Rack-B | rack_location: Stage-Left-Gallery | circuits: 96",
                "Emergency house-light contactor passed monthly drop-out verification.",
                "Patchbay labeling tape on tie-lines ten through twenty was replaced.",
                "Spare breaker handles sit inside the locked electrician cabinet.",
                "Stage deck floor pockets were blown out after carpentry strike.",
                "Marquee Rack-B | control_protocol: sACN-E1.31 | universe: 14",
                "Two booth checks reported steady exhaust fan level throughout rehearsal.",
            ],
            gold_indices=[4, 9],
        ),
        dict(
            kind="assigned",
            family="cryostat_carousel_slots",
            question="For cryostat sample changer Keldor CR-9, what is stage_sensor_id and what is carousel_capacity?",
            fields={"stage_sensor_id": "str", "carousel_capacity": "int"},
            texts=[
                "Helium recovery manifold check valve seated cleanly after warm purge.",
                "Keldor CR-4 settings: stage_sensor_id: CX-1050, carousel_capacity: 16",
                "Transfer siphon O-rings were greased lightly with Apiezon before cooldown.",
                "Draft engineering sketch for Keldor CR-9 listed an older 18-slot wheel that was never milled.",
                "Vacuum foreline trap sorbent pellets were baked out over the weekend.",
                "Radiation shield baffles returned gleaming from ultrasonic cleaning.",
                "Hall bay crane limit switches were verified prior to magnet move.",
                "Keldor CR-9 -> stage_sensor_id := CX-1094",
                "Liquid nitrogen level alarm chime was muted briefly during sensor swap.",
                "Sample puck labels were laser-etched onto anodized aluminum tags.",
                "Keldor CR-9 -> carousel_capacity := 24",
                "Cryo-pump compressor cooling loop flow gauge read nominal on Monday.",
            ],
            gold_indices=[7, 10],
        ),
        dict(
            kind="assigned",
            family="trashrack_bar_alloy",
            question="For hydro intake trashrack Headgate TR-2, what is rake_hoist_id and what is screen_bar_grade?",
            fields={"rake_hoist_id": "str", "screen_bar_grade": "str"},
            texts=[
                "Debris skip dumpster beside the forebay bridge was emptied twice after freshet.",
                "Headgate TR-5 settings: rake_hoist_id: RH-05, screen_bar_grade: Carbon-A36",
                "Draft procurement table penciled Carbon-A36 for Headgate TR-2 before river corrosion tests.",
                "Headgate TR-2 settings: rake_hoist_id: RH-02, drive_voltage: 480V",
                "Acoustic fish deterrent transducer array mounted on wingwall B passed ping test.",
                "Differential head transmitter impulse lines were flushed clear of silt.",
                "Walkway grating clips above bay two were tightened during quarterly walk.",
                "One divers inspection result noted clean sill concrete along the left pier.",
                "Spillway gate seal heater breaker was tagged off for summer maintenance.",
                "Forebay staff gauge board repainting finished ahead of schedule.",
                "Headgate TR-5 maintenance card records fresh epoxy paint on upper struts.",
                "Headgate TR-2 settings: bar_spacing_mm: 45, screen_bar_grade: Duplex-2205",
            ],
            gold_indices=[3, 11],
        ),
        # --- control (cases 16..19): both gold inside baseline ---
        dict(
            kind="control",
            family="hive_scale_tare",
            question="For beekeeping hive scale Meadow Apiary-7, what is radio_channel and what is frame_tare_grams?",
            fields={"radio_channel": "str", "frame_tare_grams": "int"},
            texts=[
                "Load cell weather boot sealant around the bottom stand remained supple.",
                "Meadow Apiary-7 card: radio_channel = ch-14",
                "Windbreak slats along the western orchard edge were re-stapled after gusts.",
                "Queen excluder frames for hive rows four and five were stacked in the barn.",
                "Meadow Apiary-3 load cell battery dropped to forty percent last Tuesday.",
                "Brood chamber moisture quilt shavings were swapped for fresh cedar.",
                "Meadow Apiary-7 card: frame_tare_grams = 1650",
                "Two field checks confirmed an even base level across the cinderblock stand.",
                "Meadow Apiary-7 archived 2022: frame_tare_grams = 1420 (retired deep-box frame).",
                "Meadow Apiary-3: radio_channel: ch-19, frame_tare_grams: 1890",
                "Draft proposal unapproved for Meadow Apiary-7: frame_tare_grams = 2100.",
            ],
            gold_indices=[1, 6],
        ),
        dict(
            kind="control",
            family="lehr_zone_gas",
            question="For glass annealing lehr Cinderline L3, what is belt_mesh_code and what is atmosphere_blend?",
            fields={"belt_mesh_code": "str", "atmosphere_blend": "str"},
            texts=[
                "Cinderline L3 | belt_mesh_code: BM-309 | width_mm: 1800",
                "Optical pyrometer viewport window was swapped during line changeover.",
                "Conveyor tension counterweight pins were lubricated with graphite paste.",
                "Cooling hood louver damper actuator passed stroke calibration.",
                "Cinderline L3 | atmosphere_blend: dry-argon-98",
                "Packing table rollers at the cold end received fresh urethane sleeves.",
                "One shift result recorded steady annealing zone gradient overnight.",
                "Spare thermocouple sheathing rods are racked behind bay door seven.",
                "Cinderline L1: belt_mesh_code: BM-204, atmosphere_blend: dry-nitrogen",
                "Cinderline L3 retired draft: atmosphere_blend = forming-gas-5 (superseded before commissioning).",
            ],
            gold_indices=[0, 4],
        ),
        dict(
            kind="control",
            family="pasteurizer_hold_sec",
            question="For dairy pasteurizer Cloverdale HTST-2, what is divert_valve_ref and what is holding_time_sec?",
            fields={"divert_valve_ref": "str", "holding_time_sec": "int"},
            texts=[
                "CIP spray ball rotation indicators blinked green throughout caustic wash.",
                "Balance tank float valve diaphragm was replaced on Sunday morning.",
                "Cloverdale HTST-2 -> divert_valve_ref := DV-208",
                "Plate pack tie-bar lengths were measured after gasket torquing.",
                "Chilled water glycol loop differential held steady across morning run.",
                "Cream separator desludger drain line ran clear during rinse cycle.",
                "Chart recorder ink cartridge was changed at 0500 hours.",
                "Cloverdale HTST-2 -> holding_time_sec := 18",
                "Cloverdale HTST-4: divert_valve_ref: DV-404, holding_time_sec: 22",
                "Unapproved pilot memo for Cloverdale HTST-2: holding_time_sec = 19.",
                "Archived 2021 record for Cloverdale HTST-2: holding_time_sec = 16 (old coil length).",
                "Cloverdale HTST-2 shift note: holding tank level checked, two gaskets replaced.",
            ],
            gold_indices=[2, 7],
        ),
        dict(
            kind="control",
            family="tunnel_scanner_port",
            question="For wind tunnel pressure scanner Vortex Array-8, what is manometer_bank and what is reference_port_mode?",
            fields={"manometer_bank": "str", "reference_port_mode": "str"},
            texts=[
                "Honeycomb flow straightener screen was brushed clean of insect debris.",
                "Pitot rake traversing sting passed backlash verification.",
                "Test section acrylic viewing panes were polished with anti-static mist.",
                "# Vortex Array-8\nmanometer_bank = MB-08",
                "Acoustic lining panels in the diffuser bay stayed securely riveted.",
                "# Vortex Array-8\nreference_port_mode = differential-static",
                "Fan blade pitch actuator hydraulic reservoir topped up by half a liter.",
                "Two zero-wind checks logged stable transducer level readings.",
                "Vortex Array-2: manometer_bank: MB-02, reference_port_mode: static-plenum",
                "Retired manual sheet for Vortex Array-8: reference_port_mode = ambient-room.",
                "Draft calibration note for Vortex Array-8: reference_port_mode = barometric-compensated (awaiting lab sign-off).",
            ],
            gold_indices=[3, 5],
        ),
        # --- ambiguous (cases 20..23): gold length 1 ---
        dict(
            kind="ambiguous",
            family="deicer_boom_reach",
            question="For airport de-icing rig Tarmac Rig-14, what is glycol_tank_code and what is boom_reach_meters?",
            fields={"glycol_tank_code": "str", "boom_reach_meters": "int"},
            texts=[
                "Cab beacon strobes were replaced after the first November squall.",
                "Tarmac Rig-14 | glycol_tank_code = GT-14B",
                "Nozzle swivel seals held steady during the Type IV flow test.",
                "Heater burner igniter electrodes were gapped and cleaned in bay three.",
                "Hose reel spring brake pawls were inspected before winter standby.",
                "Apron parking spot drainage grate near hangar four was cleared of slush.",
                "One pre-season result noted uniform spray fan angle from both basket tips.",
                "Spare hydraulic filter cartridges sit in locker D-09.",
                "# Tarmac Rig-14 (current build sheet)\nboom_reach_meters = 18",
                "# Tarmac Rig-14 (current operations card)\nboom_reach_meters = 21",
                "Tarmac Rig-09 | boom_reach_meters = 16",
            ],
            gold_indices=[1],
        ),
        dict(
            kind="ambiguous",
            family="bikeshare_uplink_mode",
            question="For bike-share dock hub Elmwood Hub-22, what is kiosk_serial and what is backhaul_uplink?",
            fields={"kiosk_serial": "str", "backhaul_uplink": "str"},
            texts=[
                "Docking latch solenoid springs on slots one through six were lubricated.",
                "Curbside bollard reflectors along the north apron were bolted tight.",
                "Tap-to-pay reader faceplate showed zero condensation after morning mist.",
                "Spare front wheel baskets were stacked in the central depot cage.",
                "Elmwood Hub-22 settings: kiosk_serial: EK-2209, rack_slots: 18",
                "Touchscreen brightness auto-dimmer calibrated cleanly at dusk.",
                "Two field checks verified solid anchor bolt torque setting on the baseplate.",
                "Pavement decal arrow at the station entrance was touched up with thermoplastic.",
                "Selection of backhaul_uplink for Elmwood Hub-22 is still pending carrier survey and awaiting sign-off from city transit.",
                "Elmwood Hub-11 settings: kiosk_serial: EK-1102, backhaul_uplink: LTE-M-dual",
            ],
            gold_indices=[4],
        ),
        dict(
            kind="ambiguous",
            family="ferry_ramp_relief_bar",
            question="For ferry ramp hydraulics Soundview Slip-3, what is cylinder_pack_id and what is relief_pressure_bar?",
            fields={"cylinder_pack_id": "str", "relief_pressure_bar": "int"},
            texts=[
                "Apron hinge pin grease zerks received marine-grade synthetic fill.",
                "Timber fender pilings along the east wingwall were inspected by skiff.",
                "Warning barrier gate strobe lens was wiped free of salt spray.",
                "Soundview Slip-1 | cylinder_pack_id = CP-101",
                "Deck anti-skid plates near the toll apron were swept after high tide.",
                "Hydraulic oil sample bottle sent for particle count analysis returned normal.",
                "Soundview Slip-3 | cylinder_pack_id = CP-304",
                "One shift inspection logged dry hose fittings inside the west valve vault.",
                "Soundview Slip-3 sub-plan A proposes relief_pressure_bar = 210 for standard tide loads.",
                "Soundview Slip-3 sub-plan B proposes relief_pressure_bar = 245 for heavy freight crossings.",
                "Soundview Slip-1 | relief_pressure_bar = 195",
                "No decision memo yet selects between sub-plan A and sub-plan B for Soundview Slip-3.",
            ],
            gold_indices=[6],
        ),
        dict(
            kind="ambiguous",
            family="frost_fan_blade_pitch",
            question="For orchard frost fan Hillcrest Fan-6, what is propeller_hub_id and what is blade_pitch_class?",
            fields={"propeller_hub_id": "str", "blade_pitch_class": "str"},
            texts=[
                "Propane vaporizer copper coil fittings passed soap-bubble leak test.",
                "Tower guy-anchor turnbuckles were re-checked after autumn plowing.",
                "Hillcrest Fan-6 -> propeller_hub_id := PH-06",
                "Inversion mast thermistor wire ties were replaced at nine meters.",
                "Engine exhaust rain flapper hinge freed smoothly with penetrating oil.",
                "Gearbox sight glass showed clean amber lubricant before first freeze.",
                "Two pre-season results reported balanced rotor tracking setting on standby.",
                "Access ladder safety gate spring was tightened at the tower base.",
                "[Hillcrest Fan-6 active card]\nblade_pitch_class: steep-climb",
                "[Hillcrest Fan-6 field log]\nblade_pitch_class: low-drag",
                "Hillcrest Fan-2: propeller_hub_id: PH-02, blade_pitch_class: standard-sweep",
            ],
            gold_indices=[2],
        ),
    ]

    return [_build_case(i, **spec) for i, spec in enumerate(specs)]


def _self_check() -> str:
    data = cases()
    assert len(data) == 24, f"Expected 24 cases, got {len(data)}"

    kind_counts = Counter(c["kind"] for c in data)
    expected_counts = {
        "natural": 8,
        "collision": 4,
        "assigned": 4,
        "control": 4,
        "ambiguous": 4,
    }
    assert dict(kind_counts) == expected_counts, f"Bad kind counts: {kind_counts}"

    families = {c["family"] for c in data}
    assert 20 <= len(families) <= 24, f"Bad family count: {len(families)}"

    all_ids: set[str] = set()
    baseline_positions: Counter[int] = Counter()
    missing_positions: Counter[int] = Counter()
    natural_missing_types: Counter[str] = Counter()

    for idx, case in enumerate(data):
        assert case["question"].strip(), f"Empty question at {idx}"
        assert len(case["fields"]) == 2, f"Expected 2 fields at {idx}"
        field_names = list(case["fields"].keys())
        field_types = list(case["fields"].values())
        assert all(t in ("int", "str") for t in field_types), f"Bad field type at {idx}"

        heads = case["heads"]
        assert 10 <= len(heads) <= 12, f"Bad head count {len(heads)} at {idx}"
        ids = list(heads.keys())
        for pos, hid in enumerate(ids):
            assert re.fullmatch(r"[0-9a-f]{16}", hid), f"Bad hex id {hid}"
            assert hid == _hid(idx, pos), f"Unexpected id hash at {idx}/{pos}"
            assert hid not in all_ids, f"Duplicate global id {hid}"
            all_ids.add(hid)

        baseline = case["baseline"]
        assert len(baseline) == 8 and baseline == ids[:8], f"Bad baseline at {idx}"

        gold = case["gold"]
        kind = case["kind"]
        if kind == "ambiguous":
            assert len(gold) == 1, f"Ambiguous must have 1 gold at {idx}"
            assert gold[0] in baseline, f"Ambiguous gold must be in baseline at {idx}"
            baseline_positions[ids.index(gold[0])] += 1
        elif kind == "control":
            assert len(gold) == 2, f"Control must have 2 gold at {idx}"
            assert all(g in baseline for g in gold), f"Control gold must be in baseline at {idx}"
            baseline_positions[ids.index(gold[0])] += 1
            baseline_positions[ids.index(gold[1])] += 1
        else:
            assert len(gold) == 2, f"Expected 2 gold at {idx}"
            assert gold[0] in baseline, f"First gold must be in baseline at {idx}"
            assert gold[1] not in baseline, f"Second gold must be outside baseline at {idx}"
            baseline_positions[ids.index(gold[0])] += 1
            missing_positions[ids.index(gold[1])] += 1

        if kind == "natural":
            # Question must not leak raw underscore field names.
            for fname in field_names:
                assert fname not in case["question"], f"Raw field name in natural question {idx}: {fname}"
            assert "_" not in case["question"], f"Underscore in natural question {idx}"

            miss_text = heads[gold[1]]
            for forbidden in (":", "=", ":=", "_"):
                assert forbidden not in miss_text, f"Forbidden '{forbidden}' in natural missing gold {idx}: {miss_text}"
            norm_miss = _normalize_text(miss_text)
            for fname in field_names:
                norm_key = _normalize_text(fname)
                assert norm_key not in norm_miss, f"Normalized key '{norm_key}' leaked in {idx}: {miss_text}"
                assert fname not in miss_text, f"Raw field '{fname}' leaked in {idx}: {miss_text}"
            assert not re.search(r"\b(?:int|str)\b", miss_text, re.IGNORECASE), (
                f"Standalone int/str token in natural missing gold {idx}: {miss_text}"
            )
            assert not re.search(r"\[[^\]]*:[^\]]*\]", miss_text), (
                f"Bracketed [k: v] form in natural missing gold {idx}: {miss_text}"
            )
            natural_missing_types[field_types[1]] += 1

        if kind == "collision":
            missing_field = field_names[1]
            miss_text = heads[gold[1]]
            assign_pat = re.compile(rf"\b{re.escape(missing_field)}\b[^.\n]{{0,40}}(?:=|:|:=)")
            assert assign_pat.search(miss_text), f"Collision gold missing explicit assign at {idx}"
            other_hits = [
                hid for hid, text in heads.items()
                if hid != gold[1] and assign_pat.search(text)
            ]
            assert other_hits, f"Collision missing competing distractor at {idx}"

        if kind == "assigned":
            missing_field = field_names[1]
            miss_text = heads[gold[1]]
            assign_pat = re.compile(rf"\b{re.escape(missing_field)}\s*(?:=|:|:=)\s*\S+")
            assert assign_pat.search(miss_text), f"Assigned gold missing explicit assign at {idx}: {miss_text}"

    assert 4 <= natural_missing_types["int"] <= 5, f"Bad natural int count: {natural_missing_types}"
    assert 3 <= natural_missing_types["str"] <= 4, f"Bad natural str count: {natural_missing_types}"
    assert set(baseline_positions.keys()) == set(range(8)), f"Baseline positions not fully spread: {baseline_positions}"
    assert set(missing_positions.keys()) == set(range(8, 12)), f"Missing positions not fully spread: {missing_positions}"

    canonical = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(canonical).hexdigest()

    print(f"cases={len(data)} families={len(families)} unique_ids={len(all_ids)}")
    print(f"kinds={dict(kind_counts)}")
    print(f"natural_missing_types={dict(natural_missing_types)}")
    print(f"baseline_gold_positions={dict(sorted(baseline_positions.items()))}")
    print(f"missing_gold_positions={dict(sorted(missing_positions.items()))}")
    print(f"manifest_sha256={digest}")
    return digest


if __name__ == "__main__":
    _self_check()
