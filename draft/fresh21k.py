"""Blind synthetic draft fixture suite for Sprint 21k (Project Squirrel).

Phase II development research only. Authored without inspecting any selector
implementation code or earlier sprint fixture drafts.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter


def _head_id(case_index: int, pos: int) -> str:
    """Return a deterministic 16-hex-char opaque head identifier."""
    seed = f"fresh21k/{case_index}/{pos}".encode("utf-8")
    return hashlib.sha256(seed).hexdigest()[:16]


def _normalize(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def _build_case(
    index: int,
    *,
    kind: str,
    family: str,
    question: str,
    fields: dict[str, str],
    texts: list[str],
    gold_positions: list[int],
) -> dict:
    heads = {_head_id(index, pos): text for pos, text in enumerate(texts)}
    ids = list(heads.keys())
    return {
        "kind": kind,
        "family": family,
        "question": question,
        "fields": fields,
        "heads": heads,
        "baseline": ids[:8],
        "gold": [ids[pos] for pos in gold_positions],
    }


def cases() -> list[dict]:
    """Return 24 independent blind synthetic engineering scenarios."""
    raw_specs = [
        # --- natural (8 cases: 5 int, 3 str) ---
        dict(
            kind="natural",
            family="cnc-spindle-coolant",
            question=(
                "For the Kestrel-5X mill, what lubricant grade feeds the spindle loop "
                "and at what pressure in kPa does the bypass relief valve lift?"
            ),
            fields={"coolant_grade": "str", "relief_pressure_kpa": "int"},
            gold_positions=[1, 9],
            texts=[
                "Shop log: floor air manifold for Bay 2 held steady at 620 kPa during Monday's shift.",
                "Kestrel-5X mill service card: coolant_grade = mineral-synthetic EP46.",
                "Toolchanger carousel on the Falcon-2V lathe indexes 24 pockets per revolution.",
                "Packing note: replacement spindle drawbar springs shipped in oil-paper sleeves.",
                "Osprey-3X mill bypass valve lifts at 510 kilopascals under heavy roughing loads.",
                "Coolant mist collector cartridge replacement scheduled every 900 spindle hours.",
                "Chip auger gearbox on Kestrel-5X mill uses ISO VG 220 synthetic gear oil.",
                "Ambient bay temperature sensors recorded 21 degrees Celsius near the west wall.",
                "Way-lube pump reservoir on the Osprey-3X mill holds four liters of slideway oil.",
                "When the spindle head runs hot on the Kestrel-5X mill, its bypass valve lifts once hydraulic force passes 640 kilopascals.",
                "Before the autumn seal retrofit, the Kestrel-5X mill bypassed at 580 kilopascals, though that spring cartridge was retired.",
            ],
        ),
        dict(
            kind="natural",
            family="lorawan-soil-beacon",
            question=(
                "On MeadowNode B4, what mounting style holds the radio aerial "
                "and how many minutes separate routine telemetry transmissions?"
            ),
            fields={"antenna_mount": "str", "uplink_interval_min": "int"},
            gold_positions=[5, 8],
            texts=[
                "Battery audit: lithium thionyl cells across Plot C averaged 3.55 volts.",
                "Gateway Ridge-1 forwarded 1420 packets across sub-GHz band plans yesterday.",
                "MeadowNode B2 wakes its transceiver every 15 minutes during irrigation checks.",
                "Weather shield brackets for the north orchard survived 75 km/h gusts.",
                "Soil probe cable jackets in Plot A were upgraded to rodent-resistant braid.",
                "MeadowNode B4 hardware sheet: antenna_mount: fiberglass mast.",
                "Drainage trench sensor calibration drifted less than two percent over winter.",
                "Spare solar charge regulators are stocked in bin 14 at the shed.",
                "Under normal dry-season scheduling, MeadowNode B4 wakes its transceiver every 25 minutes to report moisture readings upstream.",
                "MeadowNode B4 was never approved to transmit on a 10 minute cadence during spring calibration.",
            ],
        ),
        dict(
            kind="natural",
            family="wafer-rinse-bench",
            question=(
                "What bath temperature in degrees Celsius does the Cascade-R2 rinse bench maintain, "
                "and which filtration canister sits on its recirculation loop?"
            ),
            fields={"bath_temp_c": "int", "filter_cartridge": "str"},
            gold_positions=[0, 10],
            texts=[
                "Cascade-R2 rinse bench setpoints: bath_temp_c = 42.",
                "Nitrogen purge manifold upstream of Bench 4 operates at 0.35 MPa.",
                "Resistivity meter probe B requires quarterly buffer verification.",
                "Quarterly drain trap inspection cleared all sediment catchers in Wet Bay 1.",
                "Exhaust damper actuators on Hood-9 responded within 1.8 seconds.",
                "Quartz tank lid latches were replaced with PFA-coated fasteners.",
                "Cascade-R1 rinse bench circulates deionized flow through a Sartopure PP3 canister.",
                "Cleanroom particle monitor logged zero excursion events on Tuesday.",
                "Chemical supply tote #18 contains fresh isopropyl drying solvent.",
                "Legacy Cascade-R2 rinse bench builds shipped with a wound polypropylene element that was discontinued last March.",
                "Recirculated water on the Cascade-R2 rinse bench is polished solely through a Pall Emflon II canister.",
            ],
        ),
        dict(
            kind="natural",
            family="amr-dock-charger",
            question=(
                "At Tugger Bay North-3, which alloy forms the docking paddles "
                "and what steady current in amperes flows during bulk charging?"
            ),
            fields={"contact_alloy": "str", "charge_current_amp": "int"},
            gold_positions=[6, 11],
            texts=[
                "Floor safety beacons at Crosswalk 4 flash amber whenever forks exceed 50 cm.",
                "Fleet scheduler keeps a minimum twelve percent reserve before routing to dock.",
                "Optical docking fiducial targets were wiped down on Sunday night.",
                "Tugger Bay South-1 rectifier delivers a steady 120 amps throughout bulk charging.",
                "Wheel encoder drift stayed under 0.4 degrees per hundred meters of travel.",
                "Warehouse Wi-Fi handoff tests measured 38 ms roaming between aisles 6 and 7.",
                "Tugger Bay North-3 spec sheet: contact_alloy := silver-nickel.",
                "Thermal camera sweep showed no hotspot above 44 C on Bay West-2 cables.",
                "An early commission note listed 70 amps for Tugger Bay North-3 prior to the heavier busbar upgrade.",
                "Replacement bumper switches arrived in shipment carton 402.",
                "Charging apron paint striping was renewed with anti-static epoxy.",
                "Once an automated tug latches onto Tugger Bay North-3, the rectifier holds a flat ninety-five amps until cells hit eighty percent.",
            ],
        ),
        dict(
            kind="natural",
            family="vaccine-reefer",
            question=(
                "How many hours of unpowered holdover does PolarCrate-7 guarantee, "
                "and which latent-heat packs line its insulated walls?"
            ),
            fields={"holdover_hours": "int", "phase_material": "str"},
            gold_positions=[2, 8],
            texts=[
                "Courier manifest #918 cleared cold-dock intake at 06:15 local time.",
                "Outer shell drop tests on the composite lid showed no corner cracking.",
                "PolarCrate-7 qualification card: holdover_hours: 36.",
                "Bluetooth temperature logger batteries were swapped prior to depot dispatch.",
                "Tamper-evident zip seals for Clinic Route 3 are numbered consecutively.",
                "Gasket compression checks passed on all six hinged courier cases.",
                "Ambient tarmac exposure averaged 31 C during ramp loading tests.",
                "PolarCrate-5 maintains steady payload coldness using PlusICE E8 packs.",
                "Passive thermal buffering inside PolarCrate-7 relies exclusively on Rubitherm RT4 slabs packed along all four liners.",
                "Reconditioning freezers in Depot B run at minus twenty degrees overnight.",
            ],
        ),
        dict(
            kind="natural",
            family="sdi-video-encoder",
            question=(
                "For the PrismCast U4 encoder, what audio compression format ships on the contribution stream "
                "and how many frames span each closed group of pictures?"
            ),
            fields={"audio_codec": "str", "gop_length_frames": "int"},
            gold_positions=[4, 9],
            texts=[
                "Genlock tri-level sync distributor fed all rack units with under 8 ns jitter.",
                "PrismCast U2 encoder repeats keyframes every 60 frames on its backup path.",
                "Rack airflow intake filters were vacuumed ahead of the weekend broadcast.",
                "SFP+ optical transceiver power levels measured minus 4.2 dBm on fiber A.",
                "PrismCast U4 encoder baseline: audio_codec = AAC-LC.",
                "Loudness normalizer holds program dialogue at minus 24 LKFS.",
                "Redundant DC power shelf swapped cleanly onto feed B during failover drill.",
                "Closed-caption packetizer verified CEA-708 passthrough on channel 2.",
                "Studio Tally controller firmware updated to build 4.11 without rebooting.",
                "By default, keyframes repeat every 48 video frames on the PrismCast U4 encoder so downstream splicers recover quickly.",
                "Older PrismCast U4 encoder presets forced keyframes every 24 frames, which was dropped after bandwidth audits.",
            ],
        ),
        dict(
            kind="natural",
            family="ozone-contact-basin",
            question=(
                "In Basin Delta-2, what geometry is used for the ozone diffusers "
                "and how many seconds does water reside inside the mixing chambers?"
            ),
            fields={"diffuser_shape": "str", "contact_dwell_sec": "int"},
            gold_positions=[7, 10],
            texts=[
                "Turbidity analyzers at the sand-filter outlet averaged 0.14 NTU.",
                "Off-gas thermal destruct catalyst bed operated smoothly at 310 C.",
                "Basin Delta-1 retains treated flow for 240 seconds across three baffles.",
                "Backwash blower belts on Train A were retensioned to spec.",
                "Residual quenching tank uses bisulfite dosing controlled by ORP probe.",
                "Walkway grating fasteners around the clearwell passed corrosion audit.",
                "Generator load bank run lasted two hours with clean exhaust readings.",
                "Basin Delta-2 build note: diffuser_shape: ceramic dome.",
                "Feed-oxygen PSA concentrator dew point held below minus 62 C.",
                "Valve actuator grease tubes were logged into chemical crib shelf 3.",
                "Hydraulic baffles hold treated effluent inside Basin Delta-2 for three hundred seconds before discharging to the sand beds.",
                "Flow splitter weir gates were leveled within 2 mm after seasonal settling.",
            ],
        ),
        dict(
            kind="natural",
            family="rail-axle-counter",
            question=(
                "What DC supply voltage feeds Crossing Ward-19, "
                "and what protective coating covers its trackside steel cabinet?"
            ),
            fields={"supply_voltage_v": "int", "enclosure_finish": "str"},
            gold_positions=[3, 10],
            texts=[
                "Wheel sensor torque clamps along Spur 7 were checked at 48 Nm.",
                "Fiber splice tray inside Junction Box 3 showed 0.08 dB insertion loss.",
                "Surge arrestor cartridges on Pole 12 remained green after storm season.",
                "Crossing Ward-19 power sheet: supply_voltage_v = 24.",
                "Battery float bank autonomy measured fourteen hours under simulated outage.",
                "Diagnostic modem signal strength improved after trimming brush nearby.",
                "Conduit entry glands at South Bridge were resealed with silicone putty.",
                "Relay rack cooling fan acoustic check noted no bearing chatter.",
                "The trackside box at Crossing Ward-14 wears a galvanized alkyd enamel coat for inland service.",
                "Track circuit bond leads passed visual integrity inspection at milepost 4.",
                "The trackside box at Crossing Ward-19 wears a baked zinc-rich epoxy coat for coastal weather resistance.",
            ],
        ),
        # --- collision (4 cases) ---
        dict(
            kind="collision",
            family="bilge-separator",
            question=(
                "For HarborSkim S3, what oil alarm threshold in ppm is configured "
                "and what coalescer_stage assembly is installed?"
            ),
            fields={"oil_alarm_ppm": "int", "coalescer_stage": "str"},
            gold_positions=[2, 9],
            texts=[
                "Deck transfer pump strainer basket cleared of scale residue.",
                "Discharge monitor optical cell cleaned with mild citric rinse.",
                "HarborSkim S3 settings: oil_alarm_ppm = 15",
                "Bilge holding tank level transducer verified at zero offset.",
                "# HarborSkim S1\ncoalescer_stage: pleated cellulose",
                "Sample line solenoid valve cycled five times during sea trial.",
                "Overboard three-way diverter spring return checked under pressure.",
                "Flowmeter pulse divider calibrated against bucket timing test.",
                "Maintenance reminder: replace O-ring kit every 12 months.",
                "# HarborSkim S3\ncoalescer_stage: dual-mesh stainless",
                "# HarborSkim S5\ncoalescer_stage: sintered bronze",
            ],
        ),
        dict(
            kind="collision",
            family="flexo-press-feeder",
            question=(
                "On CartonJet M8, what ink viscosity in Zahn seconds is specified "
                "and what is its anilox_lpi rating?"
            ),
            fields={"ink_viscosity_sec": "int", "anilox_lpi": "int"},
            gold_positions=[6, 8],
            texts=[
                "Corrugated blank stacker vacuum cups swapped for softer nitrile.",
                "anilox_lpi for CartonJet M6: 360",
                "Doctor blade bevel angle verified at 35 degrees during changeover.",
                "Plate cylinder bearer rings wiped dry of solvent mist.",
                "Infrared dryer cassette 2 thermocouple replaced after drift.",
                "Feed belt tension gauge read 180 N on the drive side.",
                "CartonJet M8 press sheet: ink_viscosity_sec: 22",
                "Register camera strobe LED brightness stepped up to 70 percent.",
                "anilox_lpi for CartonJet M8: 420",
                "Draft memo for CartonJet M8 — legacy rollers used 300 lines per inch before overhaul.",
            ],
        ),
        dict(
            kind="collision",
            family="vrf-hvac-manifold",
            question=(
                "For SkyLoop Block-C, which refrigerant code circulates through the header "
                "and what is its subcool_delta_k target?"
            ),
            fields={"refrigerant_code": "str", "subcool_delta_k": "int"},
            gold_positions=[0, 11],
            texts=[
                "Unit profile = SkyLoop Block-C | refrigerant_code = R32",
                "Condensate lift pump float switch cleaned on mezzanine level.",
                "Branch box flare nuts torqued and soap-bubble leak checked.",
                "Rooftop acoustic louver panels tightened after wind survey.",
                "Defrost sensor thermistor matched reference bath within 0.3 K.",
                "Unit profile = SkyLoop Block-A | subcool_delta_k = 5",
                "Suction header closed-cell insulation taped along seams.",
                "Electronic expansion valve stepper homing confirmed after reset.",
                "Compressor crankcase heater continuity measured nominal.",
                "Unit profile = SkyLoop Block-D | subcool_delta_k = 9",
                "BMS trending interval standardized at five-minute averages.",
                "Unit profile = SkyLoop Block-C | subcool_delta_k = 7",
            ],
        ),
        dict(
            kind="collision",
            family="anechoic-turntable",
            question=(
                "On EchoStage T2, what angular step in degrees does the indexer use "
                "and which bearing_type supports the platter?"
            ),
            fields={"step_angle_deg": "int", "bearing_type": "str"},
            gold_positions=[4, 10],
            texts=[
                "Foam absorber wedges on east door inspected for moisture marks.",
                "Slip-ring brush noise floor measured below minus 82 dBu.",
                "Microphone boom laser alignment centered within 1.5 mm.",
                "Chamber floor vibration isolators charged to 4.1 bar nitrogen.",
                "[EchoStage T2 hardware sheet]\nstep_angle_deg: 2",
                "Cable tray ferrites clamped every half meter along pit wall.",
                "Optical home flag cleaned with lint-free swab.",
                "[EchoStage T1 hardware sheet]\nbearing_type: tapered roller",
                "Reference loudspeaker sweep logged smooth response above 40 Hz.",
                "Safety interlock stops rotation whenever access door opens.",
                "[EchoStage T2 hardware sheet]\nbearing_type: air-pad radial",
            ],
        ),
        # --- assigned (4 cases) ---
        dict(
            kind="assigned",
            family="pipette-liquid-handler",
            question=(
                "For DropAxis-96, how many deck slots are available "
                "and what tip_material is specified for its consumables?"
            ),
            fields={"deck_slots": "int", "tip_material": "str"},
            gold_positions=[3, 8],
            texts=[
                "Z-axis leadscrew lubricated with PTFE dry film during PM.",
                "Barcode scanner read rate hit 99.9 percent on angled racks.",
                "Wash station peristaltic tubing replaced after 200 cycles.",
                "DropAxis-96 frame spec | deck_slots: 16 | width_mm: 920",
                "HEPA canopy differential pressure held steady at 95 Pa.",
                "DropAxis-384 consumables | tip_material: conductive carbon-filled | sterile: yes",
                "Gravimetric dispense verification passed 10 uL CV threshold.",
                "Door latch reed switch continuity tested cleanly.",
                "DropAxis-96 consumables | tip_material: low-retention polypropylene | sterile: yes",
                "Ambient bench humidity read 46 percent during Tuesday run.",
            ],
        ),
        dict(
            kind="assigned",
            family="lidar-survey-gimbal",
            question=(
                "For AeroScan G5, what is the frame mass in grams "
                "and what imu_rate_hz setting is active?"
            ),
            fields={"frame_mass_g": "int", "imu_rate_hz": "int"},
            gold_positions=[1, 10],
            texts=[
                "Carbon vibration damper balls showed no shear cracks after landing.",
                "AeroScan G5 mechanical note -> frame_mass_g := 1180",
                "Lens hood anodized baffle cleaned before coastal corridor sortie.",
                "SDXC logging card sustained 140 MB/s sequential writes.",
                "GNSS dual-antenna baseline measured 1.15 meters between booms.",
                "Quick-release dovetail wedge locked without play.",
                "Power distribution rail held 24.0 V under peak scan spin-up.",
                "Field compass declination table refreshed for northern sector.",
                "Transport foam case desiccant pack turned green; replaced.",
                "AeroScan G3 telemetry profile -> imu_rate_hz := 200",
                "AeroScan G5 telemetry profile -> imu_rate_hz := 400",
            ],
        ),
        dict(
            kind="assigned",
            family="cargo-cache-proxy",
            question=(
                "On CrateKeep-East, which storage backend holds cached artifacts "
                "and what gc_window_min value is configured?"
            ),
            fields={"storage_backend": "str", "gc_window_min": "int"},
            gold_positions=[7, 9],
            texts=[
                "TLS client certificate bundle rotates automatically every 60 days.",
                "Rate limiter burst cap set to 400 concurrent fetches per subnet.",
                "CrateKeep-West settings: storage_tier: hdd, gc_window_min: 180, compression: none",
                "Prometheus scrape interval fixed at 15 seconds across edge nodes.",
                "Read-only mirror replication lag stayed under 400 ms all week.",
                "Kernel page-cache pressure eased after bumping vm.vfs_cache_pressure.",
                "Upstream registry health probe timed out once during failover test.",
                "CrateKeep-East settings: storage_backend: ceph-rgw, region: east-2",
                "Access log rotation retains compressed shards for 14 days.",
                "CrateKeep-East settings: storage_tier: nvme, gc_window_min: 45, compression: zstd",
                "DNS TTL for the cache alias remains 300 seconds.",
            ],
        ),
        dict(
            kind="assigned",
            family="baghouse-pulse-filter",
            question=(
                "For DustPulse K4, how many filter bags occupy the hopper "
                "and which purge_media cleans them?"
            ),
            fields={"bag_count": "int", "purge_media": "str"},
            gold_positions=[5, 11],
            texts=[
                "Hopper rotary airlock shear pin replaced following jam alert.",
                "Differential pressure gauge across clean plenum read 1.1 kPa.",
                "Stack opacity monitor passed zero-span optical calibration.",
                "Diaphragm valve coil impedance measured 42 ohms across row C.",
                "Exhaust fan bearing vibration averaged 1.9 mm/s RMS.",
                "DustPulse K4 hopper card: bag_count = 144",
                "DustPulse K2 maintenance card: purge_media = shop air",
                "Acoustic leak detector found zero torn seams on chamber 1.",
                "Screw conveyor trough liner inspected for abrasive wear.",
                "Header relief valve reseated cleanly at 720 kPa.",
                "Spark arrestor louver upstream of inlet cleared of soot.",
                "DustPulse K4 maintenance card: purge_media = dry nitrogen",
            ],
        ),
        # --- control (4 cases: BOTH gold heads already in baseline) ---
        dict(
            kind="control",
            family="rov-tether-winch",
            question=(
                "For TrenchPull W6, what drum capacity in meters is fitted "
                "and what brake mode engages on power loss?"
            ),
            fields={"drum_capacity_m": "int", "brake_mode": "str"},
            gold_positions=[1, 5],
            texts=[
                "Slip-ring housing nitrogen purge maintained at 0.4 bar positive.",
                "TrenchPull W6 current spec: drum_capacity_m = 650.",
                "Level-wind diamond screw greased with marine lithium complex.",
                "Load cell amplifier zeroed with tether slack on deck roller.",
                "Hydraulic power unit oil cleanliness sampled at ISO 16/14/11.",
                "TrenchPull W6 current spec: brake_mode = spring-applied fail-safe.",
                "Deck control joystick deadband widened to three percent.",
                "Fiber rotary joint optical loss remained below 1.2 dB.",
                "Archived 2022 TrenchPull W6 note: drum_capacity_m = 500, brake_mode = manual caliper (replaced).",
                "TrenchPull W4 spec: drum_capacity_m = 400, brake_mode = hydraulic lock.",
            ],
        ),
        dict(
            kind="control",
            family="tunnel-oven-burner",
            question=(
                "On HearthLine B9, what belt width in centimeters carries trays "
                "and which ignition type lights the ribbon burners?"
            ),
            fields={"belt_width_cm": "int", "ignition_type": "str"},
            gold_positions=[0, 6],
            texts=[
                "HearthLine B9 active sheet: belt_width_cm: 120.",
                "Zone 3 damper actuator linkage tightened to remove backlash.",
                "Flame rod ionization current averaged 8.5 uA during steady bake.",
                "Conveyor wire mesh splice pins checked after sanitation washdown.",
                "Exhaust canopy grease baffle trays swapped on night shift.",
                "Gas train leak test held pressure for twenty minutes with zero drop.",
                "HearthLine B9 active sheet: ignition_type: direct spark.",
                "PID autotune reduced overshoot at entry zone to 1.4 C.",
                "HearthLine B7 active sheet: belt_width_cm: 95, ignition_type: standing pilot.",
                "Retired HearthLine B9 manual (rev 1): standing pilot ignition prior to safety upgrade.",
                "Forklift dock door interlock alarm tested cleanly.",
            ],
        ),
        dict(
            kind="control",
            family="pneumatic-tube-diverter",
            question=(
                "At WardTube Node-12, what carrier diameter in millimeters is used "
                "and which seal elastomer lines the diverter shoe?"
            ),
            fields={"carrier_diam_mm": "int", "seal_elastomer": "str"},
            gold_positions=[2, 7],
            texts=[
                "Blower inverter ramped smoothly to 48 Hz during morning rush.",
                "Arrival cushion pad foam checked on pharmacy station 4.",
                "WardTube Node-12 register: carrier_diam_mm = 160.",
                "Optical transit sensor lens cleaned with antistatic wipe.",
                "Diverter stepper gearbox backlash measured under 0.5 degrees.",
                "Acoustic silencer box mounts inspected on ceiling trapeze.",
                "Station call button backlit LED replaced on west triage desk.",
                "WardTube Node-12 register: seal_elastomer = EPDM.",
                "WardTube Node-15 register: carrier_diam_mm = 110, seal_elastomer = silicone.",
                "Draft memo (unapproved) suggesting fluorocarbon seals for WardTube Node-12.",
                "Weekly blower intake filter log completed with no faults.",
            ],
        ),
        dict(
            kind="control",
            family="nacelle-yaw-brake",
            question=(
                "For GaleTurn H3, how many brake calipers ring the yaw bearing "
                "and which pad compound is currently installed?"
            ),
            fields={"caliper_count": "int", "pad_compound": "str"},
            gold_positions=[3, 4],
            texts=[
                "Yaw gear pinion grease auto-lube cartridge replaced at 40 percent.",
                "Tower ladder fall-arrest cable passed annual tension sign-off.",
                "Anemometer cup bearing spin test showed normal coast-down.",
                "GaleTurn H3 maintenance record: caliper_count: 8.",
                "GaleTurn H3 maintenance record: pad_compound: sintered metallic.",
                "Accumulator precharge pressure measured 88 bar at 14 C.",
                "Pitch slip-ring fiber link showed zero CRC errors over 7 days.",
                "Nacelle hatch gasket sealed cleanly against driving rain.",
                "Legacy 2023 GaleTurn H3 record: pad_compound: organic resin (superseded).",
                "GaleTurn H1 maintenance record: caliper_count: 6, pad_compound: ceramic blend.",
            ],
        ),
        # --- ambiguous (4 cases: 1 confirmed baseline gold head, second unresolved) ---
        dict(
            kind="ambiguous",
            family="dry-etch-scrubber",
            question=(
                "For PlasmaClean X7, what exhaust flow in L/min is maintained "
                "and which neutralizer agent doses the wet column?"
            ),
            fields={"exhaust_flow_lpm": "int", "neutralizer_agent": "str"},
            gold_positions=[2],
            texts=[
                "Scrubber packing media pressure drop read 0.7 kPa across tower.",
                "Recirculation pump mechanical seal flush line cleared of deposits.",
                "PlasmaClean X7 verified spec: exhaust_flow_lpm = 1800.",
                "pH probe glass bulb conditioned overnight in KCl storage fluid.",
                "Mist eliminator mesh pad inspected during weekend tool idle.",
                "Drain sump conductivity transmitter matched handheld meter.",
                "Burn-box quartz igniter electrode gap reset to 3.2 mm.",
                "Nitrogen dilution solenoid responded cleanly on interlock test.",
                "Current sheet A (dated 2026-10) for PlasmaClean X7: neutralizer_agent = calcium hydroxide.",
                "Secondary scrubber PlasmaClean X4 uses potassium hydroxide.",
                "Current sheet B (dated 2026-10) for PlasmaClean X7: neutralizer_agent = sodium carbonate.",
            ],
        ),
        dict(
            kind="ambiguous",
            family="solar-anti-island-relay",
            question=(
                "For GridGuard R4, what trip delay in milliseconds is configured "
                "and which communications protocol carries SCADA alarms?"
            ),
            fields={"trip_delay_ms": "int", "comms_protocol": "str"},
            gold_positions=[6],
            texts=[
                "CT shorting block screws verified tight after metering audit.",
                "Phase-angle drift threshold passed synthetic waveform injection.",
                "Enclosure heater thermostat set to kick in below 5 C.",
                "Surge suppressor LED indicators all green in inverter bay 3.",
                "GridGuard R2 live relay profile: comms_protocol = IEC 61850.",
                "Event recorder NTP drift remained inside 2 ms of GPS grandmaster.",
                "GridGuard R4 live relay profile: trip_delay_ms = 160.",
                "DC auxiliary battery bank load test passed 90-minute runtime.",
                "GridGuard R4 comms_protocol selection is still pending sign-off between DNP3 and Modbus TCP.",
                "Arc-flash label on feeder panel updated after breaker study.",
            ],
        ),
        dict(
            kind="ambiguous",
            family="espresso-boiler-pid",
            question=(
                "On SteamForge P2, what is the boiler volume in milliliters "
                "and what group head temperature in degrees Celsius is targeted?"
            ),
            fields={"boiler_volume_ml": "int", "group_temp_c": "int"},
            gold_positions=[0],
            texts=[
                "SteamForge P2 spec card: boiler_volume_ml = 750.",
                "Rotary vane pump bypass set to 9.0 bar static against blind basket.",
                "Scale filter cartridge logged 380 liters since last swap.",
                "Solid-state relay heatsink paste refreshed behind side panel.",
                "Steam wand ball-joint O-ring replaced to stop minor weep.",
                "Flow restrictor jet cleared with ultrasonic bath cycle.",
                "Drip tray drain hose slope checked to eliminate pooling.",
                "Pressurestat deadband narrowed to 0.08 bar during bench tune.",
                "Ambient cafe water hardness tested at 58 ppm CaCO3.",
                "SteamForge P2 light-roast sub-plan: group_temp_c = 94.",
                "PID derivative term clamped to suppress overshoot after pull.",
                "SteamForge P2 dark-roast sub-plan: group_temp_c = 89.",
            ],
        ),
        dict(
            kind="ambiguous",
            family="fiber-fusion-splicer",
            question=(
                "On CoreWeld F8, what clamp force in newtons grips the fiber "
                "and what arc duration in milliseconds is programmed?"
            ),
            fields={"clamp_force_n": "int", "arc_duration_ms": "int"},
            gold_positions=[5],
            texts=[
                "V-groove ceramic rails brushed clean with dry lens tissue.",
                "CMOS alignment camera brightness balanced across X and Y axes.",
                "Electrode tips replaced after 2400 recorded discharge arcs.",
                "Shrink-sleeve heater oven ramp completed in 28 seconds.",
                "Cleaver diamond blade rotated to fresh facet index 6.",
                "CoreWeld F8 bench record: clamp_force_n: 18.",
                "Battery pack health check showed 91 percent remaining capacity.",
                "Estimated splice loss averaged 0.02 dB on single-mode sample.",
                "Commissioning memo (Bench West) for CoreWeld F8: arc_duration_ms = 1200.",
                "Commissioning memo (Bench East) for CoreWeld F8: arc_duration_ms = 1550.",
                "Wind-protector lid damper hinge adjusted for smooth closure.",
            ],
        ),
    ]

    return [_build_case(i, **spec) for i, spec in enumerate(raw_specs)]


def _self_check() -> None:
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
    assert dict(kind_counts) == expected_counts, f"Bad kind counts: {dict(kind_counts)}"

    families = {c["family"] for c in data}
    assert 20 <= len(families) <= 24, f"Expected 20-24 families, got {len(families)}"

    seen_ids: set[str] = set()
    natural_missing_types = Counter()

    for idx, c in enumerate(data):
        kind = c["kind"]
        assert c["question"].strip(), f"Empty question at case {idx}"
        assert isinstance(c["fields"], dict) and len(c["fields"]) == 2
        field_names = list(c["fields"].keys())
        field_types = list(c["fields"].values())
        assert all(t in ("int", "str") for t in field_types)
        first_field, missing_field = field_names[0], field_names[1]

        heads = c["heads"]
        assert 10 <= len(heads) <= 12, f"Case {idx} head count {len(heads)} out of range"
        head_ids = list(heads.keys())
        for hid in head_ids:
            assert hid not in seen_ids, f"Duplicate head ID {hid}"
            seen_ids.add(hid)
            assert re.fullmatch(r"[0-9a-f]{16}", hid), f"Bad head ID format: {hid}"

        baseline = c["baseline"]
        assert len(baseline) == 8 and baseline == head_ids[:8], f"Bad baseline at case {idx}"

        gold = c["gold"]
        assert len(gold) == (1 if kind == "ambiguous" else 2), f"Bad gold length at case {idx}"
        assert all(gid in heads for gid in gold), f"Gold ID missing from heads at case {idx}"
        overlap = len(set(gold) & set(baseline))
        assert overlap == (2 if kind == "control" else 1), f"Bad baseline overlap at case {idx}: {overlap}"

        if kind == "natural":
            natural_missing_types[c["fields"][missing_field]] += 1
            for fname in field_names:
                assert fname not in c["question"], f"Raw field name {fname} in natural question {idx}"
            missing_ids = [gid for gid in gold if gid not in baseline]
            assert len(missing_ids) == 1
            mtext = heads[missing_ids[0]]
            for bad in (":", "=", "_", ":="):
                assert bad not in mtext, f"Forbidden char {bad!r} in natural missing record {idx}: {mtext!r}"
            norm_text = _normalize(mtext)
            for fname in field_names:
                norm_key = _normalize(fname)
                assert norm_key not in norm_text, (
                    f"Normalized key {norm_key!r} leaked in natural case {idx}: {mtext!r}"
                )
                assert fname not in mtext, f"Raw field {fname!r} leaked in natural case {idx}"
            assert not re.search(r"\b(int|str)\b", mtext, re.IGNORECASE), (
                f"Type token leaked in natural case {idx}: {mtext!r}"
            )
            assert not re.search(r"\[[^\]\n]+:[^\]\n]+\]", mtext), (
                f"Bracketed kv leaked in natural case {idx}: {mtext!r}"
            )

        elif kind == "collision":
            missing_ids = [gid for gid in gold if gid not in baseline]
            assert len(missing_ids) == 1
            mid = missing_ids[0]
            assign_pat = re.compile(
                rf"\b{re.escape(missing_field)}\b(?:\s+for\s+[^:=\n]+)?\s*(:=|:|=)"
            )
            assert assign_pat.search(heads[mid]), f"Collision gold missing assignment at case {idx}"
            distractors_with_field = [
                hid
                for hid, txt in heads.items()
                if hid not in gold and assign_pat.search(txt)
            ]
            assert distractors_with_field, f"No colliding distractor at case {idx}"

        elif kind == "assigned":
            missing_ids = [gid for gid in gold if gid not in baseline]
            assert len(missing_ids) == 1
            mid = missing_ids[0]
            assign_pat = re.compile(rf"\b{re.escape(missing_field)}\b\s*(:=|:|=)")
            assert assign_pat.search(heads[mid]), f"Assigned gold missing assignment at case {idx}"

    assert 4 <= natural_missing_types["int"] <= 5, f"Unexpected natural int count: {natural_missing_types}"
    assert 3 <= natural_missing_types["str"] <= 4, f"Unexpected natural str count: {natural_missing_types}"

    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    digest = hashlib.sha256(canonical).hexdigest()

    print(f"total_cases={len(data)}")
    print(f"kind_counts={dict(sorted(kind_counts.items()))}")
    print(f"natural_missing_types={dict(sorted(natural_missing_types.items()))}")
    print(f"family_count={len(families)}")
    print(f"unique_head_ids={len(seen_ids)}")
    print(f"manifest_sha256={digest}")


if __name__ == "__main__":
    _self_check()
