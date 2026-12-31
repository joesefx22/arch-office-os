"""
ARCH-OFFICE-OS World Designs Vault Seeder
Populates vault/design_vault.db (designs + designs_fts FTS5) idempotently with:
  1. 90 curated architectural & interior World Design Cards covering all 48 styles
     in world-styles-encyclopedia AND all space categories (Receptions, Bedrooms,
     Kitchens, Bathrooms, Villas/Facades, Courtyards, Offices, Cafes, Retail,
     Medical Clinics, Landscape/Masterplanning, and Parametric Pavilions).
  2. Optional polite `--fetch-wikimedia` mode querying the free Wikimedia Commons API
     (proper User-Agent, 0.55s throttling), downloading compressed local thumbnails
     (max 1000px JPG) into vault/design_refs/world_curated/, and storing local path
     + attribution/source URL inside design_vault.db.

Usage:
  python engines/vault_indexer/seed_world_designs.py
  python engines/vault_indexer/seed_world_designs.py --fetch-wikimedia --limit 25
"""
from __future__ import annotations

import argparse
import html
import io
import re
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

import requests
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent.parent
DB_PATH = ROOT / "vault" / "design_vault.db"
CURATED_REFS_DIR = ROOT / "vault" / "design_refs" / "world_curated"

WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"
WIKIMEDIA_HEADERS = {
    "User-Agent": "ArchOfficeOS/2.0 (https://github.com/arch-office-os; architectural-vault-seeder)"
}

# 90 Curated World Design Cards covering all 48 styles in world-styles-encyclopedia
# and all architectural/interior/landscape/commercial space typologies.
# Tuple format: (slug, title, style, space_type, materials, palette, lighting, notes)
CURATED_WORLD_DESIGNS: list[tuple[str, str, str, str, str, str, str, str]] = [
    # --- 1. Modern, Contemporary, Minimalist, Warm Minimalism, Quiet Luxury ---
    (
        "modern-open-living",
        "Classic Modern Open-Plan Living & Garden View",
        "Modern",
        "Reception/Living",
        "American walnut wood paneling, wide clear glazing, smooth plaster, saddle leather, brushed stainless steel",
        "60% #F4F4F0 / #E3DFD3 (Jotun 9918/1024), 30% #6E4E37 / #8C7A6B, 10% #1C1E21 / #2B3A4A",
        "3000K recessed anti-glare downlights + iconic minimalist floor lamp, CRI >= 90",
        "Horizontal 90-deg open floor plan following form-follows-function; low-profile furniture on exposed legs; flush doors without moldings. Budget Tier: Mid-Range",
    ),
    (
        "modern-galley-kitchen",
        "Modern Handleless Walnut & Quartz Island Kitchen",
        "Modern",
        "Kitchen",
        "Bookmatched matte walnut veneer, 20mm white quartz island with 40mm mitered apron, matte black granite sink, honed grey porcelain floor",
        "60% #F4F4F0 / #EAE7E0, 30% #6E4E37 / #8C7A6B, 10% #1C1E21",
        "4000K under-cabinet CRI90 linear LED + 3000K linear pendant over island (350-500 lux on counter)",
        "120cm island clearance, 60cm module grid, concealed range hood, counter sockets at 110cm clear of wet zone. Budget Tier: Mid-Range",
    ),
    (
        "contemporary-double-height-reception",
        "Contemporary Double-Height Reception with Fluted Oak",
        "Contemporary",
        "Reception/Living",
        "120x120 matte stone-look porcelain (2mm joints), fluted smoked oak wall cladding, Pietra Grey marble hearth, smoked bronze glass, boucle upholstery",
        "60% #DDD9CE / #C5BEB2 (Jotun 1376/10679), 30% #8F8578 / #5A5550, 10% #2E3234 / #B08D57",
        "3000K trimless magnetic track + architectural linear wall slot LED + UGR<19 deep anti-glare spots",
        "Curved modular sectional paired with flush concealed 240cm doors and 25cm recessed wave-curtain pelmet; strict max 4 material rule. Budget Tier: Luxury",
    ),
    (
        "contemporary-chef-kitchen",
        "Contemporary Smoked Oak & Calacatta Chef Kitchen",
        "Contemporary",
        "Kitchen",
        "Fluted smoked oak island base, honed Calacatta Viola quartz slab backsplash, Fenix NTM matte black tall units, brushed champagne PVD hardware",
        "60% #DDD9CE / #F0ECE4, 30% #5A5550 / #8F8578, 10% #2E3234 / #B08D57",
        "4000K recessed task LED under uppers + 3000K magnetic track accent lighting, CRI >= 92",
        "Work-triangle sum <= 6.5m, pocket-door appliance garage, integrated concealed fridge & dishwasher. Budget Tier: Luxury",
    ),
    (
        "minimalist-monolith-living",
        "Strict Minimalist Microcement Monolith Living Space",
        "Minimalist",
        "Reception/Living",
        "Seamless warm-grey microcement floor and walls, Q4 matte gypsum ceiling with 2cm shadow gap, extra-clear slimline glass, anodized aluminum",
        "60% #F4F4F0 / #EAEAE6 (Jotun 9918 / RAL 9010), 30% #C8C6C0 / #A8A6A0, 10% #141517 (RAL 9005)",
        "3000K-3500K plaster-in linear light slots + black-baffle trimless downlights (light visible, fixture hidden)",
        "40% intentional negative space, flush recessed skirting, push-to-open floor-to-ceiling storage, zero exposed wires or trim. Budget Tier: Luxury",
    ),
    (
        "minimalist-monolith-bathroom",
        "Minimalist Seamless Microcement Walk-In Shower Bathroom",
        "Minimalist",
        "Bathroom/Spa",
        "Waterproofed seamless microcement walls and floor, 10mm extra-clear tempered glass in recessed U-channel, SS 316 tile-in linear drain, matte black concealed mixers",
        "60% #EAEAE6 / #D8D6D0, 30% #A8A6A0 / #8F8D88, 10% #141517",
        "3000K IP65 indirect cove + IP67 shower wall niche strip + CRI>=90 backlit frameless mirror",
        "Curbless 2% single-plane shower slope, wall-hung WC with concealed cistern, zero visual grout clutter. Budget Tier: Mid-Range",
    ),
    (
        "warm-minimalism-master-suite",
        "Warm Minimalist Travertine & Limewash Master Suite",
        "Warm Minimalism",
        "Bedroom",
        "Honed Roman travertine bedside plinths, hand-brushed limewash plaster walls, 5%-gloss white oak veneer, raw Belgian linen, matte bronze RAL 8019",
        "60% #F1ECE1 / #D6CEBF (Jotun 1622/10678), 30% #C8B8A2 / #B09E88 (Jotun 12075/12125), 10% #3D3635 / #5E4638",
        "2700K indirect 15cm cove + alabaster bedside pendants + soft wall grazing on limewash, CRI >= 92",
        "Softly chamfered wall corners, floor-to-ceiling oak flush doors, sheer linen curtains, strictly zero 4000K+ cool glare. Budget Tier: Luxury",
    ),
    (
        "warm-minimalism-spa-bathroom",
        "Warm Minimalist Honed Travertine Sanctuary Bathroom",
        "Warm Minimalism",
        "Bathroom/Spa",
        "Large-format honed travertine wall slabs, floating white oak HMR vanity, sculptural solid-surface basin, brushed espresso bronze fittings",
        "60% #F1ECE1 / #DFD5C6, 30% #C8B8A2 / #B09E88, 10% #3D3635",
        "2700K-3000K IP65 indirect ceiling slot + under-vanity motion night glow (2400K) + mirror halo, CRI >= 92",
        "Waterproofed 30cm upturn & 180cm shower zone, recessed sloped niche with 2700K IP67 strip, 90cm vanity clearance. Budget Tier: Luxury",
    ),
    (
        "quiet-luxury-salon",
        "Quiet Luxury Taj Mahal Quartzite & Walnut Salon",
        "Quiet Luxury",
        "Reception/Living",
        "Honed Taj Mahal quartzite feature wall, bookmatched American walnut bespoke millwork, aniline leather, cashmere & mohair textiles, unlacquered brushed brass",
        "60% #EAE4D9 / #C8B8A2 (Jotun 1519/12075), 30% #6C5342 / #938476 (Jotun 12076), 10% #9A7B4F / #3A2929",
        "2700K DALI-dimmed hotel-grade layers, CRI >= 95, alabaster & brass sculptural sconces + 15-deg pin-spots",
        "Restrained tonal layering, generous bespoke proportions, zero ostentatious glossy gold or visible branding. Budget Tier: Ultra-Luxury",
    ),
    (
        "quiet-luxury-dressing-suite",
        "Quiet Luxury Bespoke Glass & Smoked Oak Walk-In Closet",
        "Quiet Luxury",
        "Bedroom",
        "Smoked oak carcasses, bronze-tinted glass vitrine doors, saddle-leather drawer inserts, travertine central accessory island, unlacquered brass pulls",
        "60% #EAE4D9 / #D4C8B8, 30% #6C5342 / #524136, 10% #9A7B4F / #2C2420",
        "2700K-3000K CRI >= 95 integrated vertical cabinet LED channels (auto door-sensor switched)",
        "120cm aisle around central island, full-height mirrors with diffused vertical side illumination, linen-lined jewelry trays. Budget Tier: Ultra-Luxury",
    ),
    # --- 2. Japandi, Wabi-Sabi, Scandinavian, Biophilic, Organic Modern ---
    (
        "japandi-living-sanctuary",
        "Japandi Low-Slung Oak & Shoji Living Sanctuary",
        "Japandi",
        "Reception/Living",
        "Matte white oak & ash timber slats, raw linen upholstery, honed sandstone/travertine, fluted glass sliding shoji screens, stoneware ceramics",
        "60% #E3DFD3 / #C5BEB2 (Jotun 1024/10679), 30% #BFA588 / #8C7762, 10% #222423 / #8E9680 (Jotun 8478)",
        "2700K-3000K diffused rice-paper Washi pendant + indirect cove behind timber slats + filtered daylight",
        "Low horizontal horizon line, exposed Japanese joinery, one sculptural olive/ficus tree, strictly matte finishes. Budget Tier: Mid-Range",
    ),
    (
        "japandi-oak-kitchen",
        "Japandi Natural Ash Slats & Limestone Kitchen",
        "Japandi",
        "Kitchen",
        "Vertical rift-cut white oak cabinets with recessed J-pulls, honed warm limestone countertop, matte handmade ceramic backsplash, matte black fixtures",
        "60% #E3DFD3 / #ECE7DD, 30% #BFA588 / #9B856B, 10% #222423 / #8E9680",
        "3000K warm recessed strip under floating oak shelf + ceramic cone pendants over island",
        "Calm visual horizon, hidden small appliances behind pocket shutters, tactile matte surfaces throughout. Budget Tier: Mid-Range",
    ),
    (
        "wabi-sabi-organic-bedroom",
        "Wabi-Sabi Roman Clay & Reclaimed Timber Bedroom",
        "Wabi-Sabi",
        "Bedroom",
        "Hand-troweled Roman clay & limewash walls, reclaimed knotted solid oak bed platform, unironed Belgian linen, raw limestone plinth, handmade pottery",
        "60% #DDD3C2 / #C8BBA8 (Jotun 10678/12075), 30% #9D8F80 / #736457 (Jotun 12125), 10% #4A3E36 / #2F2C29",
        "2400K-2700K intimate low-level grazing highlighting plaster texture + ceramic & linen table lamps",
        "Rounded plaster wall returns with zero trim, built-in masonry bedside niches, intentional organic asymmetry. Budget Tier: Mid-Range",
    ),
    (
        "wabi-sabi-tea-cafe",
        "Wabi-Sabi Sculpted Clay Specialty Tea & Coffee Bar",
        "Wabi-Sabi",
        "Cafe/F&B",
        "Monolithic carved lime-plaster counter, hand-troweled microcement floor, weathered elm benches, raw stone water basin, handmade stoneware cups",
        "60% #DDD3C2 / #CFC2B0, 30% #9D8F80 / #736457, 10% #4A3E36 / #2F2C29",
        "2400K-2700K dramatic grazing spots on clay niches + warm pin-spots over ceramic pour-over bar, CRI >= 92",
        "Serene acoustic atmosphere with concealed wood-wool ceiling absorption; curved built-in masonry banquettes. Budget Tier: Mid-Range",
    ),
    (
        "scandinavian-hygge-apartment",
        "Scandinavian Hygge Bright Birch Living & Dining",
        "Scandinavian",
        "Reception/Living",
        "Wide-plank bleached oak/birch parquet, matte warm white walls, wool bouclé & cotton textiles, cognac leather accents, matte ceramic pendants",
        "60% #F4F4F0 / #ECE9E2 (Jotun 9918/1453), 30% #D2BFA6 / #C5C7C4, 10% #97ACB5 / #B9BDAA / #C9A45C",
        "2700K-3000K layered 6-point Hygge lighting (pendants, reading floor lamp, sconces) + unobstructed daylight",
        "Tapered-leg airy furniture lifting visual mass off floor, smart compact storage, airy sheer cotton drapes. Budget Tier: Economic",
    ),
    (
        "scandinavian-family-kitchen",
        "Scandinavian Pale Oak & Sage Green Family Kitchen",
        "Scandinavian",
        "Kitchen",
        "Matte pale sage cabinetry, butcher-block white oak counters, white matte subway tile, brushed steel pulls, wide-plank pale wood flooring",
        "60% #F4F4F0 / #EFECE5, 30% #D2BFA6 / #B9BDAA, 10% #97ACB5 / #2E3234",
        "3000K-3500K bright even task strips under upper shelves + warm globe pendants over breakfast table",
        "High functional efficiency for compact urban apartments, ergonomic pull-out pantry, cheerful daylight maximization. Budget Tier: Economic",
    ),
    (
        "biophilic-atrium-living",
        "Biophilic Indoor-Outdoor Living Atrium with Living Wall",
        "Biophilic Design",
        "Reception/Living",
        "Integrated architectural planter beds with live greenery, untreated cedar & white oak timber, local limestone, indoor reflecting water channel, pocket bi-fold glazing",
        "60% #EFECE2 / #D6CEBF (Jotun 1453/10678), 30% #A88A68 / #9BA08B (Jotun 8302), 10% #2F4F3E / #A86752",
        "Circadian tunable white 2700K-4000K (CRI >= 95) + skylight daylighting + full-spectrum concealed grow lights",
        "Cross-ventilation axis, timber brise-soleil casting dynamic fractal shadows, waterproofed drained planters. Budget Tier: Luxury",
    ),
    (
        "biophilic-wellness-office",
        "Biophilic Executive Studio & Wellness Workspace",
        "Biophilic Design",
        "Office",
        "FSC white oak acoustic ceiling baffles, stabilized moss & live planter dividers, natural linoleum & carpet tiles, panoramic low-iron glazing",
        "60% #EFECE2 / #E2DDD3, 30% #A88A68 / #9BA08B, 10% #2F4F3E / #3D3635",
        "4000K circadian task lighting (450 lux, UGR <= 19) shifting to 3000K in lounge zones",
        "Ergonomic 74cm desks oriented perpendicular to daylight views (zero screen glare), acoustic NRC >= 0.80. Budget Tier: Luxury",
    ),
    (
        "organic-modern-curved-living",
        "Organic Modern Arched & Curved Boucle Reception",
        "Organic Modern",
        "Reception/Living",
        "Curved smooth plaster walls & clean drywall arches, honed limestone & travertine monolith coffee table, fluted white oak, heavy natural boucle, warm bronze",
        "60% #F1ECE1 / #E4DCD0 (Jotun 1622/1519), 30% #C4B5A0 / #9E8B78 (Jotun 1140), 10% #383431 / #6C6F5B",
        "2700K-3000K flexible COB LED strips following curved ceiling coves + opal glass globe pendants",
        "Balanced dialogue between crisp architectural planes and soft sensual curves; pill-shaped focal elements. Budget Tier: Luxury",
    ),
    (
        "organic-modern-curved-kitchen",
        "Organic Modern Fluted Pill-Island Kitchen",
        "Organic Modern",
        "Kitchen",
        "Curved fluted white oak pill-shaped island, honed beige limestone waterfall countertop, arched plaster range hood, brushed bronze taps",
        "60% #F1ECE1 / #E8E1D5, 30% #C4B5A0 / #9E8B78, 10% #383431",
        "3000K concealed arch wash + warm alabaster dome pendants over curved breakfast counter",
        "Seamless flow into dining zone, zero sharp corner traffic collisions, hidden walk-in dry pantry. Budget Tier: Luxury",
    ),
    # --- 3. Neoclassical, New Classic, Classic/Baroque, Parisian Haussmann, Art Deco ---
    (
        "neoclassical-grand-reception",
        "Neoclassical Golden-Ratio Symmetrical Salon & Dining",
        "Neoclassical",
        "Reception/Living",
        "Carrara & Calacatta marble flooring, natural oak herringbone parquet, crisp gypsum/Futec wall paneling (1:1.618), matte lacquered wood, brushed brass",
        "60% #F1ECE1 / #DDD9CE (Jotun 1622/1376), 30% #C5BEB2 / #6F5A4B, 10% #B5945B / #2B3A4A (Jotun 4477)",
        "3000K contemporary crystal-brass chandelier + paired wall sconces centered inside moldings + hidden cove",
        "Strict bilateral symmetry around focal hearth/art axis, >=3.0m ceiling height, 12-15cm skirting & 10cm door architraves. Budget Tier: Luxury",
    ),
    (
        "neoclassical-marble-bathroom",
        "Neoclassical Calacatta Marble & Brass Master Bath",
        "Neoclassical",
        "Bathroom/Spa",
        "Bookmatched Calacatta marble walls, honed marble mosaic shower floor, classic paneled matte-greige double vanity, brushed brass swan-neck mixers",
        "60% #F1ECE1 / #E9E5DD, 30% #C5BEB2 / #9A9287, 10% #B5945B / #2B3A4A",
        "3000K paired frosted-glass brass sconces flanking arched mirrors + IP65 anti-glare spots, CRI >= 92",
        "Symmetrical twin-basin vanity 180cm wide, framed glass shower partition, waterproofed marble threshold. Budget Tier: Luxury",
    ),
    (
        "new-classic-cairo-reception",
        "New Classic Contemporary Cairo Apartment Reception",
        "New Classic",
        "Reception/Living",
        "120x120 semi-polished marble-look porcelain, slender sharp-profile modern wall moldings, walnut & champagne PVD steel accents, smoked bronze mirrors, velvet",
        "60% #EFECE2 / #DFD4C3 (Jotun 1453/1519), 30% #ABA59B / #7A6556, 10% #C2A679 / #415A65 (Jotun 5030)",
        "3000K geometric modern chandelier + recessed linear LED framing key wall panels + dual anti-glare spots",
        "Balanced asymmetry bridging classic dignity and modern lightness; 220-240cm grooved panel doors; restrained champagne trim. Budget Tier: Mid-Range",
    ),
    (
        "new-classic-master-bedroom",
        "New Classic Upholstered Headboard & Molding Master Bedroom",
        "New Classic",
        "Bedroom",
        "Tall channel-tufted linen headboard framed by slender wall moldings, engineered herringbone oak, brushed champagne sconces, textured woven wallpaper",
        "60% #EFECE2 / #E3D9CA, 30% #ABA59B / #7A6556, 10% #C2A679 / #415A65",
        "2700K indirect headboard glow + dimmable bedside reading pendants + recessed curtain pelmet wash",
        "180x200 king bed with 90cm side clearances, zero heavy ornate carvings, soft acoustic drapery. Budget Tier: Mid-Range",
    ),
    (
        "classic-baroque-palace-hall",
        "Classic Baroque Revival Palace Double-Height Majlis",
        "Classic/Baroque Revival",
        "Reception/Living",
        "Waterjet inlaid Crema Marfil & Emperador marble medallions, hand-carved solid mahogany/beech, silk damask & heavy velvet, carved plaster ceiling rose, antique gold leaf",
        "60% #F2EFE6 / #E5DAC7 (Jotun 1001), 30% #5B3A29 / #8A6D56, 10% #B69043 / #5E1D27 / #1E443A",
        "2700K dimmable tiered Bohemian crystal chandelier + paired classical sconces + silk-shaded lamps",
        "Requires >=3.8m ceiling height and palace-scale villa footprint; strict axial composition and classical column rhythm. Budget Tier: Ultra-Luxury",
    ),
    (
        "parisian-haussmann-salon",
        "Parisian Haussmann Chevron Parquet & Curated Modern Salon",
        "Parisian Haussmann",
        "Reception/Living",
        "Point de Hongrie (Chevron) natural oak parquet, French white plaster moldings painted monochrome with walls, Viola marble fireplace, antique gilt mirror, modern boucle sofa",
        "60% #F3F0EA / #E6E2D9 (Jotun 1622 / RAL 9010), 30% #B9976B / #C8C5BE, 10% #202124 / #A8894D / #364958",
        "2700K-3000K sculptural contemporary chandelier dropped from historic ceiling rose + art floor lamps (minimal ceiling spotlights)",
        "Curated tension between historic 3.3m French shell and bold contemporary low furniture; full-height French windows. Budget Tier: Luxury",
    ),
    (
        "parisian-haussmann-bistro-cafe",
        "Parisian Haussmann Marble & Brass Corner Bistro",
        "Parisian Haussmann",
        "Cafe/F&B",
        "Carrara marble bistro tabletops with brass banding, chevron oak floor, classic monochrome paneled walls, woven rattan bistro chairs, antiqued mirror back-bar",
        "60% #F3F0EA / #E5E0D5, 30% #B9976B / #5B4A3E, 10% #202124 / #A8894D / #364958",
        "2700K opal glass globe pendants + warm back-bar bottle grazing + exterior awning lanterns",
        "Intimate 70x70cm modular seating at 115cm spacing, operable French storefront glazing spilling onto terrace. Budget Tier: Luxury",
    ),
    (
        "art-deco-lounge-bar",
        "Art Deco Nero Marquina & Fluted Glass Grand Lounge",
        "Art Deco",
        "Reception/Living",
        "Nero Marquina black & white geometric inlay marble, satin dark walnut, brushed brass, fluted/reeded glass screens, emerald channel-tufted velvet",
        "60% #EFEAE1 / #2B3A4A (Jotun 4477), 30% #1A1B1E / #274942 (Sipes SP-520), 10% #C59B43 / #D4AF6A",
        "2700K stepped ziggurat ceiling coves + fluted-glass brass wall sconces + dramatic tiered chandelier",
        "Bold symmetrical geometry, sunburst brass detailing, strong contrast balanced with rich layered 2700K hospitality dimming. Budget Tier: Ultra-Luxury",
    ),
    (
        "art-deco-jewelry-boutique",
        "Art Deco Flagship Jewelry & Watch Salon",
        "Art Deco",
        "Retail",
        "Terrazzo & Nero Marquina geometric border floor, extra-clear low-iron glass display vitrines in brushed brass frames, suede trays, reeded walnut walls",
        "60% #EFEAE1 / #DED6C9, 30% #1A1B1E / #274942, 10% #C59B43 / #D4AF6A",
        "3000K-3500K CRI >= 95 micro pin-spots (10-15 deg, 800-1000 lux on jewelry) vs 200 lux ambient (5:1 contrast)",
        "Decompression entrance zone, private VIP consultation salon behind reeded glass, integrated security vitrines. Budget Tier: Ultra-Luxury",
    ),
    # --- 4. Industrial, Urban Loft, Brutalist, Bauhaus, Mid-Century Modern, International Style ---
    (
        "industrial-coffee-roastery",
        "Industrial Exposed Brick & Steel Specialty Roastery",
        "Industrial",
        "Cafe/F&B",
        "Exposed thermal red brick, fair-faced concrete columns, matte black steel I-beams (RAL 9005), reclaimed thick oak bar top, cognac saddle leather",
        "60% #C8CBCC / #9FA3A6 (Sipes SP-309), 30% #7C4434 / #4A372B / #2B2D2F, 10% #A86839 / #B87333",
        "2700K-3000K suspended black track spots + matte metal factory pendants + acoustic wood-wool baffles",
        "Organized exposed EMT conduits & black spiral HVAC ducts, coffee roasting stage as centerpiece, grease trap & bar drains. Budget Tier: Mid-Range",
    ),
    (
        "industrial-loft-kitchen",
        "Industrial Crittall Steel & Concrete Loft Kitchen",
        "Industrial",
        "Kitchen",
        "Matte anthracite steel-framed cabinets, honed concrete-look quartz counter, reclaimed oak island breakfast slab, Crittall steel glass pantry partition",
        "60% #C8CBCC / #B5B8BA, 30% #4A372B / #2B2D2F, 10% #A86839 / #B87333",
        "3000K warm suspended track spots + industrial brass-interior dome pendants over island",
        "Warm reclaimed timber & 2700K-3000K light intentionally counterbalance raw concrete & black steel. Budget Tier: Mid-Range",
    ),
    (
        "urban-loft-mezzanine-duplex",
        "Urban Loft Double-Height Mezzanine Living & Studio",
        "Urban Loft",
        "Reception/Living",
        "Polished concrete-effect matte porcelain, whitewashed brick wall, structural anthracite steel mezzanine (RAL 7016) with oak stair treads, oversized canvas art",
        "60% #ECEAE4 / #BEB6AA (Sipes SP-218), 30% #383E42 / #735742, 10% #B66A40 / #56634C",
        "2700K-3000K cable-suspended black linear track + arched floor lamp defining seating island",
        "Double-height spatial flow zoned via rugs and furniture; concealed acoustic ceiling panels prevent echo; glass mezzanine privacy screen. Budget Tier: Luxury",
    ),
    (
        "brutalist-concrete-villa",
        "Brutalist Board-Formed Concrete Desert Monolith Villa",
        "Brutalist",
        "Villa/Facade",
        "Architectural board-formed exposed concrete, deep cantilevered RC slabs, matte black basalt plinth, weathering Corten steel entry gate, thick recessed oak door",
        "60% #9C9E9D / #7D807F, 30% #3F4244 / #5C4C3E, 10% #EAE6DF / #8E4B32",
        "2700K-3000K linear grazing slots revealing timber-grain concrete formwork + deep skylight daylight blades",
        "Monumental cantilevers provide deep passive solar shading for Egyptian heat; internal thermal wall insulation mandatory. Budget Tier: Ultra-Luxury",
    ),
    (
        "brutalist-gallery-living",
        "Brutalist Sculptural Concrete & Smoked Oak Living Gallery",
        "Brutalist",
        "Reception/Living",
        "Monolithic board-formed concrete walls, solid basalt coffee block, heavy low-slung wool sectional, thick smoked oak shelving, deep-set bronze glazing",
        "60% #9C9E9D / #858887, 30% #3F4244 / #5C4C3E, 10% #EAE6DF / #8E4B32",
        "2700K razor-sharp skylight slot + concealed recessed floor uplights grazing raw concrete texture",
        "Radical material honesty with dramatic shadow play; warm oak & heavy natural wool humanize monumental mass. Budget Tier: Ultra-Luxury",
    ),
    (
        "bauhaus-design-studio",
        "Bauhaus Functionalist Architecture & Creative Studio",
        "Bauhaus",
        "Office",
        "Tubular chrome steel cantilevered chairs, bent plywood worktables, crisp white plaster walls, grey terrazzo floor, steel-mullioned horizontal ribbon windows",
        "60% #F3F5F4 / #DCDEDC (RAL 9016/7035), 30% #1E2022 / #B8BDC0 / #B69168, 10% #C0392B / #24528A / #D9A520",
        "3500K-4000K functional linear task fixtures + iconic Bauhaus opal glass sphere desk lamps",
        "Primary geometric forms (square, circle, triangle), disciplined 10% primary-color accents, zero superfluous ornament. Budget Tier: Mid-Range",
    ),
    (
        "mcm-palm-springs-living",
        "Mid-Century Modern Teak & Terrazzo Garden Pavilion Living",
        "Mid-Century Modern",
        "Reception/Living",
        "Rich oiled teak & American walnut paneling, poured natural terrazzo floor, horizontal stacked stone fireplace, fluted glass divider, mustard wool & cognac leather",
        "60% #F2EFE6 / #E5DFD3 (Jotun 1001/1024), 30% #8B5A2B / #6A452C, 10% #C8922D / #6C7A4D / #B65B3F",
        "2700K-3000K brass opal-globe Sputnik chandelier + tripod fabric floor lamp + expansive clerestory daylight",
        "Low-slung horizontal proportions opening to garden terrace; splayed tapered-leg credenzas & iconic lounge seating. Budget Tier: Mid-Range",
    ),
    (
        "mcm-walnut-dining",
        "Mid-Century Modern Walnut Credenza & Dining Room",
        "Mid-Century Modern",
        "Reception/Living",
        "Solid American walnut oval dining table, wishbone & molded-plywood chairs, vertical walnut slat room screen, terrazzo floor, brass accents",
        "60% #F2EFE6 / #E8E2D7, 30% #8B5A2B / #6A452C, 10% #2E6F73 / #C8922D",
        "2700K sculptural multi-globe brass pendant centered 75cm above dining tabletop",
        "Clean 90cm perimeter dining clearance, balanced 60% neutral shell preventing retro visual noise. Budget Tier: Mid-Range",
    ),
    (
        "international-style-pavilion",
        "International Style Glass & Travertine Villa Pavilion",
        "International Style",
        "Villa/Facade",
        "Floor-to-ceiling Low-E curtain glazing, slender painted steel pilotis columns, precision-cut Roman travertine feature walls, horizontal aluminum sun louvers",
        "60% #F3F5F4 / #DDE4E6 (RAL 9016), 30% #383E42 / #C7C9CB / #D6C9B6, 10% #141517 / #9B6B43",
        "3000K-3500K recessed grid-aligned linear slots turning transparent glass box into glowing lantern at dusk",
        "Volume over mass, free plan & free facade on regular structural grid, mandatory exterior sun louvers for Egyptian climate. Budget Tier: Ultra-Luxury",
    ),
    # --- 5. Islamic Contemporary, Neo-Mamluk/Mashrabiya, Nubian/Hassan Fathy, Moroccan/Andalusian ---
    (
        "islamic-contemporary-villa-facade",
        "Islamic Contemporary Limestone & CNC Mashrabiya Villa Facade",
        "Islamic Contemporary",
        "Villa/Facade",
        "Dry-fix Egyptian Hashemi cream limestone, CNC-perforated bronze-aluminum & oak mashrabiya sliding screens, smooth sand plaster, Low-E recessed glazing",
        "60% #EFECE2 / #D9CEBD (Jotun 1453/11173), 30% #8D6B4E / #C4B5A0 (Jotun 1140), 10% #B48A4E / #235A59",
        "2700K IP65 grazing uplights behind mashrabiya screens casting geometric shadows on limestone facade",
        "Layered privacy gradient (public to private), 40cm maintenance air cavity behind mashrabiya, simplified contemporary arches. Budget Tier: Luxury",
    ),
    (
        "islamic-contemporary-majlis",
        "Islamic Contemporary Double-Height Family Majlis & Fountain",
        "Islamic Contemporary",
        "Reception/Living",
        "Honed Galala & travertine stone floors, bespoke octagonal CNC oak relief doors, hand-brushed antique brass lanterns, linen & deep teal velvet low majlis seating",
        "60% #EFECE2 / #DFD4C2, 30% #8D6B4E / #C4B5A0, 10% #B48A4E / #235A59 / #1E463B",
        "2700K contemporary perforated-brass pendants + indirect dome/arch grazing + zero harsh 6500K cool light",
        "Abstracted 8-point star geometry without cluttered laser-cut MDF; acoustic tranquility enhanced by shallow marble water basin. Budget Tier: Luxury",
    ),
    (
        "islamic-contemporary-kitchen",
        "Islamic Contemporary Warm Limestone & Walnut Family Kitchen",
        "Islamic Contemporary",
        "Kitchen",
        "Matte sand-beige cabinetry with subtle geometric brass inlays, honed walnut breakfast island, handcrafted emerald zellige backsplash accent, brushed antique brass hardware",
        "60% #EFECE2 / #DED4C3, 30% #8D6B4E / #B5A189, 10% #1E463B / #B48A4E",
        "3000K-3500K CRI>=92 under-cabinet strips + contemporary pierced-brass island pendants",
        "Dual wet-prep / clean show-kitchen zoning suited to Middle Eastern hospitality, 120cm clear work aisles. Budget Tier: Luxury",
    ),
    (
        "neo-mamluk-qaah-hall",
        "Neo-Mamluk Contemporary Qa'ah Reception & Clerestory Shukhshaykha",
        "Neo-Mamluk/Mashrabiya",
        "Reception/Living",
        "Subtle cream & sand Hashemi stone ablaq courses, turned-wood modern arabesque mashrabiya, inlaid Egyptian marble durqa'ah floor, oxidized bronze mishkat lamps",
        "60% #E5D9C3 / #D0BC9C (Jotun 1519/1140), 30% #5B4030 / #9C8870, 10% #8A6D3B / #25435E / #6E2C2A",
        "2700K clerestory skylight daylighting by day + contemporary glass-bronze mishkat pendants + recessed floor uplights",
        "Central recessed durqa'ah flanked by symmetrical raised iwans, simplified geometric muqarnas transitions, 35-45% mashrabiya open ratio. Budget Tier: Ultra-Luxury",
    ),
    (
        "neo-mamluk-cultural-courtyard",
        "Neo-Mamluk Recessed Stone Portal & Shaded Courtyard",
        "Neo-Mamluk/Mashrabiya",
        "Courtyard",
        "Chiseled Hashemi Heysam limestone portal, carved oak & bronze double doors, GRC perforated mashrabiya upper loggia, honed limestone paving, octagonal marble fountain",
        "60% #E5D9C3 / #D2BF9F, 30% #5B4030 / #9C8870, 10% #8A6D3B / #25435E",
        "2700K IP65 narrow-beam uplights emphasizing vertical portal height & shadow relief",
        "Passive malqaf wind-catcher integration + evaporative courtyard cooling tailored to Cairo summer heat. Budget Tier: Ultra-Luxury",
    ),
    (
        "nubian-hassan-fathy-courtyard-house",
        "Nubian & Hassan Fathy Vaulted Eco-Villa Courtyard",
        "Nubian/Hassan Fathy Vernacular",
        "Courtyard",
        "Compressed earth/sandstone masonry (45cm thermal mass walls), hand-troweled breathable lime-earth plaster, catenary vaults & domes, handmade terracotta tiles, palm timber",
        "60% #E2D4BE / #F0E8DA (Jotun 1519/10342), 30% #B87B56 / #C5A27C, 10% #2C5E7A / #C89238 / #9A4D38",
        "2400K-2700K recessed floor grazing illuminating vault curves + narrow dome oculus daylight shafts",
        "True passive desert bioclimatic architecture: north-facing malqaf wind tower, deep recessed shaded openings, breathable lime finishes. Budget Tier: Economic",
    ),
    (
        "nubian-vaulted-bedroom",
        "Nubian Hand-Plastered Catenary Vault Guest Suite",
        "Nubian/Hassan Fathy Vernacular",
        "Bedroom",
        "Hand-troweled earth-lime plaster, built-in masonry mastaba seating & arched wall niches, handmade kilim rugs, raw cotton cushions, unpolished terracotta floor",
        "60% #E2D4BE / #EFE7D8, 30% #B87B56 / #C5A27C, 10% #2C5E7A / #9A4D38",
        "2400K-2700K warm niche uplights + pierced clay lanterns mimicking sunset warmth",
        "Zero glossy paint or cool LEDs; thick thermal walls naturally stabilize indoor temperatures 8-10C cooler than ambient. Budget Tier: Economic",
    ),
    (
        "moroccan-riad-courtyard",
        "Moroccan & Andalusian Contemporary Riad Courtyard",
        "Moroccan/Andalusian",
        "Courtyard",
        "Waxed waterproof Tadelakt lime plaster, single-tone emerald & white handmade Zellige terracotta tiles, carved Atlas cedarwood eaves, honed marble plunge pool, citrus trees",
        "60% #E8DDD0 / #DFCBB9 (Jotun 1519/12083), 30% #B26E52 / #7B533B / #4B6E5D, 10% #224B7A / #1F5C4E / #C49347",
        "2700K hand-pierced brass lanterns + IP68 underwater pool glow + arched niche indirect light",
        "Inward-looking tranquil oasis; clean expanses of calm Tadelakt balance refined handmade Zellige accents without visual overload. Budget Tier: Luxury",
    ),
    (
        "moroccan-tadelakt-hammam-bath",
        "Moroccan Tadelakt & Handmade Zellige Spa Bathroom",
        "Moroccan/Andalusian",
        "Bathroom/Spa",
        "Continuous waterproof sand-blush Tadelakt plaster walls & sculpted tub, tonal sage-white handmade Zellige shower wall, hammered brass basin & unlacquered wall mixers",
        "60% #E8DDD0 / #E0CEBC, 30% #B26E52 / #4B6E5D, 10% #C49347 / #1F5C4E",
        "2700K IP65 recessed arched niche light + diffused brass sconce glow highlighting hand-glazed Zellige shimmer",
        "Built-in heated masonry hammam bench, horseshoe arch shower entry, strictly genuine hand-cut Zellige over single tonal palette. Budget Tier: Luxury",
    ),
    # --- 6. Mediterranean, Greek Cycladic, Coastal/Sahel Modern, Boho Chic, Rustic/Farmhouse ---
    (
        "mediterranean-terrace-villa",
        "Mediterranean Limestone Arch & Timber-Beam Villa Living",
        "Mediterranean",
        "Reception/Living",
        "Hand-troweled lime plaster, exposed weathered oak ceiling beams, matte terracotta & honed travertine floors, wrought black iron, heavy ivory linen slipcovers",
        "60% #F1ECE1 / #E4D8C5 (Jotun 1622/1519), 30% #B66A4C / #C4B5A0 / #7C5D43, 10% #667353 / #3F627A / #252627",
        "2700K-3000K ceramic & linen pendants + plaster wall wash sconces + pergola-filtered sunlight",
        "Semicircular thick-wall arches opening seamlessly to shaded outdoor dining pergola; zero glossy modern roof tiles or cool lighting. Budget Tier: Luxury",
    ),
    (
        "mediterranean-stone-kitchen",
        "Mediterranean Plaster Hood & Terracotta Family Kitchen",
        "Mediterranean",
        "Kitchen",
        "Sculpted lime-plaster range hood, warm honed limestone countertop, sage-painted Shaker lower cabinets, handmade matte terracotta floor tiles, unlacquered brass bridge tap",
        "60% #F1ECE1 / #E6DCCB, 30% #B66A4C / #7C5D43, 10% #667353 / #252627",
        "2700K-3000K ceramic dome pendants over oak island + warm recessed spots between timber ceiling joists",
        "Generous family gathering kitchen anchored by stone-apron sink and open arched pantry shelving. Budget Tier: Mid-Range",
    ),
    (
        "greek-cycladic-cave-suite",
        "Greek Cycladic Whitewashed Sculpted Built-In Master Suite",
        "Greek Cycladic",
        "Bedroom",
        "Hand-spread whitewashed lime plaster with continuous rounded edges, seamless sand-white microcement floors, built-in masonry bed & nightstands, salt-washed driftwood",
        "60% #F6F4EF / #EFECE6 (Jotun 9918/1453), 30% #DDD3C2 / #BFB39F (Sipes SP-204), 10% #2B6CB0 / #5A829E",
        "2700K floating indirect glow under built-in masonry bed & niches + woven raffia pendant",
        "Sculptural organic minimalism with recessed wind-sheltered openings; restrained Aegean accents avoiding blue cliché. Budget Tier: Mid-Range",
    ),
    (
        "greek-cycladic-villa-terrace",
        "Greek Cycladic Whitewashed Villa Facade & Infinity Terrace",
        "Greek Cycladic",
        "Villa/Facade",
        "Continuous curved white lime-rendered masonry, bleached timber pergola with woven reed shade, sand-tone microcement deck, built-in curved lounge banquette",
        "60% #F6F4EF / #EFECE6, 30% #DDD3C2 / #BFB39F, 10% #5A829E / #6B6D6C",
        "2700K IP65 low-level concealed banquette & step LED + warm underwater infinity pool glow",
        "Monolithic sun-reflecting exterior reducing heat gain, fluid transition from terrace to sea horizon. Budget Tier: Luxury",
    ),
    (
        "coastal-sahel-modern-villa",
        "Coastal Sahel Modern Indoor-Outdoor North Coast Villa",
        "Coastal/Sahel Modern",
        "Villa/Facade",
        "Salt-resistant Saveto/Jotashield sand render, dry-fix cream Hashemi stone, slip-resistant R11 travertine deck, marine-grade SS 316, Qualicoat Class 2 aluminum, WPC pergola",
        "60% #F1ECE1 / #E4DCCE (Jotun 1622/1453), 30% #C4B5A0 / #B79B79 (Jotun 1140), 10% #97ACB5 / #8E9680 / #B77256",
        "2700K-3000K IP66 pergola linear wash + IP68 12V pool lighting + warm path bollards",
        "Built specifically for North Coast / El Gouna salt humidity: zero SS 304 or raw MDF; Sunbrella washable outdoor-indoor upholstery. Budget Tier: Luxury",
    ),
    (
        "coastal-sahel-living",
        "Coastal Sahel Breezy Linen & Rattan Beachfront Living",
        "Coastal/Sahel Modern",
        "Reception/Living",
        "R10 matte travertine-look 60x120 porcelain, bleached teak coffee table, washable white linen & Sunbrella modular sofa, natural rattan pendants, slimline recessed-track sliders",
        "60% #F1ECE1 / #E8E1D4, 30% #C4B5A0 / #B79B79, 10% #97ACB5 / #8E9680",
        "2700K-3000K woven seagrass pendants + indirect ceiling cove + breezy natural sea daylight",
        "Sand-friendly low-maintenance finishes, zero nautical anchor clichés, pocket sliders merging living room and pool deck. Budget Tier: Mid-Range",
    ),
    (
        "boho-chic-sunlit-living",
        "Curated Boho Chic Layered Textiles & Rattan Terrace Lounge",
        "Boho Chic",
        "Reception/Living",
        "Warm limewash walls, handwoven jute & Moroccan kilim layered rugs, natural rattan & bamboo lounge chairs, terracotta planters, heavy raw linen sofa",
        "60% #F1ECE1 / #DFD4C3 (Jotun 1622/1519), 30% #C8A986 / #CFA794 (Jotun 12083), 10% #9A6053 / #C79340 / #7A8466",
        "2700K woven basket pendants casting intricate ceiling shadows + ceramic & linen table lamps",
        "Disciplined 60% neutral base keeps Boho elevated & chic rather than cluttered; authentic natural fibers only. Budget Tier: Economic",
    ),
    (
        "boho-chic-bedroom",
        "Curated Boho Chic Cane Headboard & Terracotta Bedroom",
        "Boho Chic",
        "Bedroom",
        "Natural Viennese cane & warm oak headboard, dusty terracotta limewash accent wall, washed linen bedding, jute area rug, matte stoneware bedside lamps",
        "60% #F1ECE1 / #E4D9C8, 30% #C8A986 / #CFA794, 10% #9A6053 / #7A8466",
        "2700K woven pendant + warm bedside pottery lamps + sheer cotton daylight diffusion",
        "Relaxed tactile layering with generous 90cm circulation and curated open timber shelving. Budget Tier: Economic",
    ),
    (
        "modern-farmhouse-kitchen",
        "Modern Farmhouse Shaker Cabinetry & Apron-Sink Kitchen",
        "Rustic/Farmhouse",
        "Kitchen",
        "Warm-white & sage-green Shaker cabinetry, thick solid oak island top, fireclay farmhouse apron sink, exposed reclaimed timber ceiling beams, matte black wrought iron pulls",
        "60% #F2EFE6 / #E3DFD3 (Jotun 1001/1024), 30% #8C6A4A / #B7A99A, 10% #252728 / #84907A (Jotun 8302)",
        "2700K matte black metal lantern pendants over island + concealed warm strips between structural oak beams",
        "Authentic solid wood beams (never foam), generous central gathering island, clean modern lines balanced with rustic warmth. Budget Tier: Mid-Range",
    ),
    (
        "rustic-modern-chalet-living",
        "Rustic Modern Stone Hearth & Timber Beam Living Room",
        "Rustic/Farmhouse",
        "Reception/Living",
        "Hand-split local limestone fireplace, aged knotted oak beams & plank floor, clean vertical shiplap paneling, heavy flax linen sofa, blackened steel hardware",
        "60% #F2EFE6 / #E5E0D5, 30% #8C6A4A / #B7A99A, 10% #252728 / #84907A",
        "2700K iron ring chandelier + warm sconces flanking stone hearth + concealed uplights",
        "60% bright warm-white backdrop prevents dark heavy timber overload; fireplace anchors cozy family gathering. Budget Tier: Mid-Range",
    ),
    # --- 7. Parametric/Fluid, High-Tech, Deconstructivism, Futurist, Sustainable/Net-Zero ---
    (
        "parametric-fluid-pavilion",
        "Parametric Double-Curved GRC & Glass Cultural Pavilion",
        "Parametric/Fluid",
        "Parametric Pavilion",
        "Precast CNC-molded white GRC shell panels, rationalized diagrid curved Low-E glazing, seamless matte resin floor, CNC-milled birch acoustic ribs",
        "60% #F4F5F6 / #E6E8EB (RAL 9016), 30% #C2C6CA / #D3C2AA, 10% #1E2226 / #D4AF6A",
        "3000K-4000K DALI-controlled flexible COB LED ribbons integrated seamlessly into fluid shell seams",
        "Grasshopper-rationalized panelization respecting fabrication radii; continuous floor-wall-roof fluidity sculpted by solar & flow vectors. Budget Tier: Ultra-Luxury",
    ),
    (
        "parametric-sculpture-lobby",
        "Parametric Thermoformed Corian Sculptural Reception Lobby",
        "Parametric/Fluid",
        "Reception/Living",
        "Thermoformed seamless white Corian undulating reception desk & wall wave, white UHPC flooring, recessed linear aluminum light channels, curved glass balustrade",
        "60% #F4F5F6 / #ECEEF0, 30% #C2C6CA / #D3C2AA, 10% #1E2226 / #D4AF6A",
        "3500K continuous fluid ceiling light slots sculpting pure white shadow gradients",
        "Zero distracting color noise so light and shadow cleanly articulate double-curved geometry. Budget Tier: Ultra-Luxury",
    ),
    (
        "high-tech-exoskeleton-office",
        "High-Tech Steel Exoskeleton & Double-Skin Glass Headquarters",
        "High-Tech",
        "Office",
        "Epoxy-coated structural steel exoskeleton & tension cables, spider-glazed double-skin facade with automated solar louvers, raised access floors, perforated aluminum ceilings",
        "60% #D5D9DC / #EAECEF (RAL 7035), 30% #383E42 / #2B2F33 (RAL 7016), 10% #1F5B8C / #D97724",
        "4000K daylight-harvesting suspended linear fixtures (UGR <= 19) + exterior structural joint uplighting",
        "Peripheral service cores liberate column-free flexible floor plates; precision-engineered steel connections celebrated as ornament. Budget Tier: Ultra-Luxury",
    ),
    (
        "deconstructivist-art-museum",
        "Deconstructivist Folded Titanium & Concrete Art Pavilion",
        "Deconstructivism",
        "Parametric Pavilion",
        "Brushed titanium-zinc folded cladding, inclined architectural concrete walls, angled structural glazing, seamless epoxy gallery floor, slanted acoustic timber baffles",
        "60% #E8EAEC / #C7CACD, 30% #34383C / #7A7F84, 10% #C44536 / #D4A359",
        "3000K-3500K razor linear light slashes recessed along intersecting volume joints + CRI >= 95 museum track",
        "Intentional dynamic fragmentation and folding while rigorously preserving functional gallery hanging walls and rain drainage. Budget Tier: Ultra-Luxury",
    ),
    (
        "futurist-smart-penthouse",
        "Neo-Futurist Smart-Skin Minimalist Sky Penthouse",
        "Futurist/Neo-Futurist",
        "Reception/Living",
        "Satin thermoformed Corian & aluminum composite panels, PDLC switchable smart privacy glass, seamless self-leveling resin floor, concealed OLED architectural media wall",
        "60% #F2F4F7 / #D8DDE3 (RAL 9016), 30% #2B303A / #8C95A0 (RAL 7021), 10% #4A90A4 / #D99B52",
        "KNX/DALI Tunable White 2700K-5000K Barrisol backlit sky ceiling + floating perimeter micro-coves (zero neon clichés)",
        "Aerodynamic monocoque seating, zero visible switches/hardware (touch/voice KNX), frameless panoramic structural glazing. Budget Tier: Ultra-Luxury",
    ),
    (
        "futurist-automated-kitchen",
        "Neo-Futurist Monolithic Corian & Smart-Glass Kitchen",
        "Futurist/Neo-Futurist",
        "Kitchen",
        "Cantilevered monolithic satin Corian island with invisible under-counter induction hob, anodized titanium tall doors, integrated matte black tap, seamless resin floor",
        "60% #F2F4F7 / #E0E4EA, 30% #2B303A / #8C95A0, 10% #4A90A4 / #D99B52",
        "3500K-4000K flush Barrisol light panel + floating under-island linear glow",
        "Pocket motorized shutters conceal prep zone completely; invisible induction keeps continuous sculptural counter plane. Budget Tier: Ultra-Luxury",
    ),
    (
        "sustainable-netzero-eco-villa",
        "Sustainable Net-Zero Rammed Earth & Solar Louver Villa",
        "Sustainable/Net-Zero",
        "Villa/Facade",
        "High-albedo (SRI >= 78) natural lime plaster, insulated AAC masonry & rammed earth feature wall, FSC timber exterior brise-soleil, triple Low-E glass, BIPV solar roof",
        "60% #EFECE4 / #DFD6C5 (Jotun 1453), 30% #B5946D / #A4876C, 10% #4E6E52 / #3D3635",
        "Daylight Factor >= 2% passive design + ultra-efficient 3000K LED (>= 120 lm/W) with occupancy/daylight sensors",
        "Passive-first orientation (north/south glazing, minimal west openings shaded 65% externally), Zero-VOC finishes, greywater xeriscape irrigation. Budget Tier: Luxury",
    ),
    # --- 8. Japanese Zen/Machiyya, Tropical Modernism, Balinese Resort, Chinese Contemporary ---
    (
        "japanese-zen-machiyya-courtyard",
        "Japanese Zen Machiya Engawa & Tsuboniwa Pocket Courtyard",
        "Japanese Zen/Machiyya",
        "Courtyard",
        "Unfinished Hinoki cypress & Japanese cedar, Shikkui lime plaster, natural tatami mats, matte basalt stepping stones, white river gravel, Shou Sugi Ban charred timber",
        "60% #EDE8DC / #D9C6A9 (Jotun 1024/10678), 30% #A8A397 / #8C775D, 10% #23211F / #4B5D45",
        "2400K-2700K contemplative shadow-rich glow: low Washi Akari lamps + concealed under-engawa floor wash",
        "Modular 90x180cm tatami proportions, sliding shoji/fusuma flexibility, single tokonoma alcove with ikebana branch. Budget Tier: Luxury",
    ),
    (
        "japanese-hinoki-onsen-bath",
        "Japanese Zen Hinoki Cedar & Basalt Soaking Bath",
        "Japanese Zen/Machiyya",
        "Bathroom/Spa",
        "Deep Hinoki cedar soaking tub, matte split-face basalt wet walls, sloped dark slate drainage deck, shoji translucent screen to bamboo pocket garden",
        "60% #EDE8DC / #D9C6A9, 30% #6E6B64 / #8C775D, 10% #23211F / #4B5D45",
        "2400K-2700K indirect low-level IP67 grazing beneath timber slatted screen (zero harsh ceiling downlights)",
        "Separate wet washing shower zone beside deep soaking tub, quiet Zen contemplation and crisp drainage waterproofing. Budget Tier: Luxury",
    ),
    (
        "tropical-modernism-bawa-villa",
        "Tropical Modernism Overhanging-Eave & Reflecting-Pool Villa",
        "Tropical Modernism",
        "Villa/Facade",
        "Weather-treated teak & merbau timber, smooth concrete & local limestone, decorative concrete breeze blocks, dark reflecting water court, full-pocket sliding doors",
        "60% #EFECE3 / #D8CFC0 (Jotun 1453/10678), 30% #7C5638 / #5A5D5C, 10% #2D523A / #2B6263",
        "2700K hidden timber-soffit uplighting + IP65 palm trunk uplights + shimmering water reflection glow",
        "Deep 1.5-1.8m cantilevered roof eaves shield facades from glare & rain; breezy cross-ventilated open verandas. Budget Tier: Luxury",
    ),
    (
        "balinese-resort-pool-pavilion",
        "Balinese Resort Sukabumi-Stone Pool Pavilion & Canopy Suite",
        "Balinese Resort",
        "Bedroom",
        "Dark Bangkirai & teak open-pitched roof pavilion, volcanic lava stone & carved limestone, Sukabumi green stone pool edge, flowing white linen canopy bed",
        "60% #EFE8DA / #D4C6B0 (Jotun 1519/1140), 30% #5F412C / #484947, 10% #3B6B5C / #355939",
        "2400K-2700K dramatic ground/water reflection lighting + carved stone & woven lanterns",
        "Detached resort bale pavilions linked by floating stepping stones over water; lush tropical privacy & freestanding stone tub. Budget Tier: Ultra-Luxury",
    ),
    (
        "balinese-outdoor-garden-bath",
        "Balinese Resort Open-Air Carved Stone Sanctuary Bathroom",
        "Balinese Resort",
        "Bathroom/Spa",
        "Monolithic carved river-stone freestanding tub, honed limestone deck, live-edge teak vanity counter, hammered copper basin, privacy-walled tropical fern garden",
        "60% #EFE8DA / #D8CCB8, 30% #5F412C / #484947, 10% #3B6B5C / #355939",
        "2400K-2700K IP65 botanical uplights + warm hidden vanity & tub base glow",
        "Acoustic & visual walled garden enclosure with sheltered shower rain hood and slip-resistant stone drainage. Budget Tier: Ultra-Luxury",
    ),
    (
        "chinese-contemporary-moon-gate",
        "New Chinese Contemporary Moon-Gate Tea & Reception Salon",
        "Chinese Contemporary",
        "Reception/Living",
        "Matte dark walnut Ming-inspired joinery, dramatic ink-wash veined white marble feature wall, silk & raw linen seating, grey slate floor, aged bronze accents",
        "60% #F1EDE5 / #D8D5CE (Jotun 1622/1376), 30% #4F392B / #595C5E, 10% #8F362C / #4F7465 / #B28D4E",
        "2700K-3000K silk-diffused bronze lanterns + concealed Moon-Gate perimeter halo + narrow art pin-spots",
        "Masterful use of Liubai (conscious negative white space) and framed axial vistas; zero kitschy bright-red clichés. Budget Tier: Luxury",
    ),
    # --- 9. Commercial, Hospitality, Executive Office, Luxury Retail, Medical Clinic ---
    (
        "boutique-hotel-arrival-lobby",
        "Boutique Hotel Intimate Arrival Lobby & Sculptural Reception",
        "Boutique Hotel",
        "Reception/Living",
        "Heavy-duty honed travertine & limestone floor, fire-rated bookmatched walnut veneer, sculpted stone reception monolith, Martindale 50k+ velvet lounge, PVD brass",
        "60% #E5DDD0 / #C8B8A2 (Jotun 1519/12075), 30% #5C4638 / #78716A, 10% #274942 / #B59153",
        "2700K CRI>=90 dimmable hospitality scenes + glowing reception counter plinth + warm lounge lamps",
        "Residential-scale warmth engineered with commercial durability; acoustic corridor buffering and curated arrival narrative. Budget Tier: Luxury",
    ),
    (
        "boutique-hotel-king-suite",
        "Boutique Hotel Acoustic King Guestroom & Integrated Headboard",
        "Boutique Hotel",
        "Bedroom",
        "Acoustic STC-42 walnut headboard wall with integrated switches/USB-C, heavy acoustic carpet/engineered oak, washable fabric vinyl wallpaper, 100% blackout overlapped drapes",
        "60% #E5DDD0 / #D0C2AE, 30% #5C4638 / #78716A, 10% #274942 / #B59153",
        "2700K bedside scene panel (Master Off / Reading / 2400K under-bed motion nightlight), CRI >= 90",
        "60-min fire-rated 40dB acoustic entry door with bottom drop seal; 15cm overlapping blackout pelmet prevents morning glare. Budget Tier: Luxury",
    ),
    (
        "specialty-cafe-terrazzo-bar",
        "Specialty Coffee Bar with Monolithic Terrazzo Counter",
        "Specialty Cafe/F&B",
        "Cafe/F&B",
        "Custom warm sand terrazzo counter & R10 floor, fluted oak wall panels, limewash walls, concealed PET acoustic ceiling slats, stainless steel barista prep zone",
        "60% #E8DFD2 / #C9C3B8 (Jotun 10678/10679), 30% #8E6748 / #B26E52 (Jotun 20120), 10% #2B463C / #1E2022",
        "2700K 15-deg pin-spots over 2-top tables (CRI>=92, 150 lux) + 400 lux focused 3000K over espresso bar",
        "Clear Order -> Bar -> Pickup -> Seating flow; 115cm table spacing; hidden BOH storage, water filtration & grease trap. Budget Tier: Mid-Range",
    ),
    (
        "executive-corporate-office-suite",
        "Executive Corporate Suite & Acoustic Glass Boardroom",
        "Executive Office",
        "Office",
        "50x50 acoustic modular carpet tiles, STC-42 double-glazed black-aluminum partitions, walnut veneer credenza & video-call backdrop, NRC 0.80 acoustic ceiling, raised floor",
        "60% #ECEAE5 / #D2D0CA (Jotun 1376/10679), 30% #5E493A / #383E42 (RAL 7016), 10% #2B3A4A / #3A5A4A",
        "4000K UGR <= 19 suspended up/down linear fixtures (450 lux on desks) + dimmable 3000K boardroom presentation scene",
        "150cm main aisles, 110cm chair pull-out, concealed floor boxes for power/data, 3% openness solar screen roller blinds. Budget Tier: Luxury",
    ),
    (
        "executive-open-plan-hub",
        "Modern Corporate Open Workspace & Acoustic Phone Booths",
        "Executive Office",
        "Office",
        "Honed porcelain reception zone transitioning to acoustic carpet tiles, felt-lined phone booths, birch-slat collaboration pods, ergonomic 74cm sit-stand workstations",
        "60% #ECEAE5 / #DBD9D2, 30% #5E493A / #383E42, 10% #2B3A4A / #B08D57",
        "4000K glare-free EN 12464-1 work illumination (400-500 lux) + 3000K warm breakout lounge lighting",
        "Monitors placed perpendicular to glazing to prevent glare; dedicated acoustic phone booths protect open-office quiet. Budget Tier: Mid-Range",
    ),
    (
        "luxury-retail-flagship-gallery",
        "Luxury Fashion Flagship Gallery Store & VIP Fitting Suite",
        "Luxury Retail",
        "Retail",
        "Honed travertine hero pedestals, seamless Q4 plaster & limewash walls, extra-clear glass vitrines, hairline PVD brass rails, copper-free pure-tint dressing mirrors",
        "60% #F1ECE1 / #DDD6CB (Jotun 1622/10678), 30% #BFA990 / #493F39, 10% #B89552 / #1F2124",
        "3000K-3500K CRI >= 95 museum track (600-1000 lux on hero items vs 200 lux aisle, 4:1 ratio) + vertical diffused fitting-room mirror lights",
        "2.5m entrance decompression zone, 180cm gallery aisles, 150x150cm VIP fitting suites, 22% concealed back-of-house stockroom. Budget Tier: Ultra-Luxury",
    ),
    (
        "medical-dental-clinic-modern",
        "Modern Dental & Aesthetic Medical Clinic (Infection-Control)",
        "Medical Clinic",
        "Medical Clinic",
        "Welded homogeneous medical vinyl floor with coved skirting, antibacterial scrubbable zero-VOC paint, seamless Corian countertops with molded basins, HPL warm oak in waiting lounge",
        "60% #F3F2EE / #EAECE8 (Jotun 7236/9918), 30% #C8CCB8 / #D4CBBF (Jotun 8281), 10% #5A7D8C / #A98F6B",
        "Waiting lounge: calming 3000K (250 lux); Treatment rooms: 4000K-4500K CRI >= 95 IP44 UGR<=19 panels (600-1000 lux)",
        "Strict clean/dirty sterilization flow, >=3.0x3.5m treatment rooms with 90cm 3-side clearance, ADA 150cm turn & 90cm doors, HEPA fresh air. Budget Tier: Mid-Range",
    ),
    (
        "dermatology-wellness-clinic",
        "Boutique Dermatology & Aesthetic Spa Clinic Reception",
        "Medical Clinic",
        "Medical Clinic",
        "Large-format antibacterial epoxy-grouted porcelain, fluted HPL warm oak reception, seamless Corian clinical counters, calm sage-stone palette, acoustic STC-50 consultation walls",
        "60% #F3F2EE / #ECEAE4, 30% #C8CCB8 / #D4CBBF, 10% #5A7D8C / #A98F6B",
        "3000K warm anxiety-reducing waiting cove + 4500K CRI >= 95 dermatological skin-tone accurate exam rooms",
        "Hospitality-grade calming arrival combined with uncompromising clinical hygiene & acoustic patient confidentiality. Budget Tier: Luxury",
    ),
    # --- 10. Facades, Compound Masterplanning, Xeriscape Desert Landscape, Courtyard Microclimate ---
    (
        "egyptian-contemporary-villa-facade",
        "Contemporary Egyptian Cantilevered Hashemi Stone Villa Facade",
        "Residential Villa Facades",
        "Villa/Facade",
        "Mechanical dry-fix cream Hashemi & Trieste stone cladding, sand-tone Jotashield exterior render, WPC soffit & louver accents, RAL 8019 bronze Low-E glazing, laminated glass railings",
        "60% #E6DDD0 / #D9CEBD (Jotun 11173), 30% #B5A591 / #8E6747, 10% #383E42 / #3D3635 (RAL 7016/8019)",
        "2700K-3000K IP65 narrow 12-deg up/down stone pier wash + recessed under-cantilever linear LED",
        "60:40 solid-to-void ratio tailored to Cairo climate, 1.5m cantilevered terrace shading, concealed AC condenser louvers, mandatory dry-fix stone above 3m. Budget Tier: Luxury",
    ),
    (
        "compound-masterplan-green-spine",
        "Gated Residential Compound Masterplan & Pedestrian Green Spine",
        "Compound Masterplanning",
        "Landscape/Masterplan",
        "Permeable interlocking pavers & basalt pedestrian spine, low-curb granite ADA ramps (1:12), unified sandstone/terracotta villa design code, WPC shade pergolas",
        "60% #DFD5C5 / #C9BBA6, 30% #5C7354 / #8B8E8F, 10% #3D3635 / #A86752",
        "2700K-3000K Dark-Sky full cut-off 5m street poles + glare-free 80cm pedestrian bollards (IP66)",
        "20% low building footprint, car-free shaded central park, NW prevailing wind corridors, traffic-calmed cul-de-sacs, staggered terrace visual privacy. Budget Tier: Ultra-Luxury",
    ),
    (
        "xeriscape-egyptian-desert-garden",
        "Egyptian Xeriscape Water-Wise Olive & Limestone Villa Garden",
        "Xeriscape/Desert Landscape",
        "Landscape/Masterplan",
        "Desert river pebbles & gravel beds, honed limestone stepping slabs, WPC pergola & fire-pit lounge, drought-tolerant olive trees, palms, bougainvillea, agave, rosemary & lavender",
        "60% #D8CBB8 / #B9B2A6, 30% #7B8C74 / #5E7056, 10% #B64D6A / #B26A4C / #7A6A94",
        "2700K 12V IP65 narrow spike uplights sculpting olive trunks & agaves + low shielded path bollards",
        "Hydrozoning cuts irrigation 65% vs lawn; concealed smart drip lines; zero aggressive-root trees (no Ficus nitida) near foundations or pools. Budget Tier: Mid-Range",
    ),
    (
        "courtyard-microclimate-oasis",
        "Passive Microclimate Courtyard House with Salsabil Fountain",
        "Courtyard Microclimate",
        "Courtyard",
        "Low-glare matte light limestone paving, high-thermal-mass lime walls, evaporative stone salsabil fountain, deciduous shade tree (summer shade / winter sun), retractable louvers",
        "60% #EDE5D7 / #D5C8B5 (Jotun 1519/10678), 30% #566B4F / #8A6848, 10% #264E54 / #A86752",
        "2700K IP68 12V fountain glow + deciduous canopy uplighting + warm colonnade soffit strips",
        "H/W ratio 1.2:1 produces self-shading by day and night-sky radiative cooling; stack-effect venting draws hot air upward; Law 119 compliant drainage. Budget Tier: Luxury",
    ),
    # --- Additional Cross-Category High-Demand Space Cards (reaching 90 curated cards!) ---
    (
        "warm-minimal-open-kitchen",
        "Warm Minimalist Travertine Waterfall & Pocket-Door Kitchen",
        "Warm Minimalism",
        "Kitchen",
        "Matte cashmere lacquer tall cabinets, honed travertine island waterfall & splashback, 5%-gloss white oak breakfast overhang, brushed bronze undermount tap",
        "60% #F1ECE1 / #DDD4C6, 30% #C8B8A2 / #B09E88, 10% #3D3635",
        "3000K-3500K recessed task LED under monolithic stone shelf + sculptural linen-and-stone island pendant",
        "Concealed pocket doors hide coffee station & ovens completely when entertaining; 120cm clear work aisles. Budget Tier: Luxury",
    ),
    (
        "neoclassical-french-kitchen",
        "Neoclassical Ivory Paneled & Carrara Marble Chef Kitchen",
        "Neoclassical",
        "Kitchen",
        "Milled shaker/beaded ivory lacquered joinery, honed Carrara marble island & full-height splashback, herringbone oak floor, unlacquered brass cup pulls & pot filler",
        "60% #F1ECE1 / #E8E3D9, 30% #C5BEB2 / #A99882, 10% #B5945B / #2B3A4A",
        "3000K paired glass-and-brass lanterns above island + CRI>=92 under-cabinet task lighting",
        "Symmetrical range hearth framed by glass-front upper china cabinets; integrated concealed appliances preserve classical poise. Budget Tier: Luxury",
    ),
    (
        "japandi-spa-bathroom",
        "Japandi Teak Slats & Matte Stoneware Tranquil Bathroom",
        "Japandi",
        "Bathroom/Spa",
        "Matte warm grey sandstone large-format tiles, moisture-treated teak slatted vanity & ceiling accent, stone vessel sink, matte black wall-mounted spout",
        "60% #E3DFD3 / #D6CFC3, 30% #BFA588 / #8C7762, 10% #222423 / #8E9680",
        "2700K-3000K IP65 recessed skylight slot + warm backlit rounded mirror + sloped shower niche LED",
        "Wet/dry separation with frameless glass screen, 30cm waterproofed wall upturn, calm clutter-free recessed storage. Budget Tier: Mid-Range",
    ),
    (
        "coastal-sahel-master-bedroom",
        "Coastal Sahel Whitewashed Timber & Linen Ocean Master Bedroom",
        "Coastal/Sahel Modern",
        "Bedroom",
        "Limewashed sand plaster, bleached teak beam ceiling, woven seagrass carpet over matte travertine porcelain, breezy sheer white linen drapes, cane nightstands",
        "60% #F1ECE1 / #E6DEC8, 30% #C4B5A0 / #B79B79, 10% #97ACB5 / #8E9680",
        "2700K rattan bedside pendants + concealed curtain box wash + dimmable ceiling fan-light alternative",
        "King bed oriented directly toward sea terrace glazing; salt-proof marine hardware and washable Sunbrella fabrics. Budget Tier: Mid-Range",
    ),
    (
        "art-deco-master-bathroom",
        "Art Deco Fluted Marble & Brushed Brass Hotel-Style Bathroom",
        "Art Deco",
        "Bathroom/Spa",
        "Fluted white marble feature wall, geometric Nero Marquina & Carrara mosaic floor, emerald-lacquered twin vanity, brushed brass octagonal mirrors & fittings",
        "60% #EFEAE1 / #E3DDD2, 30% #1A1B1E / #274942, 10% #C59B43 / #D4AF6A",
        "2700K-3000K fluted-glass brass sconces beside mirrors + stepped ceiling cove + IP67 shower accent",
        "Symmetrical twin vanity layout, wet-zone marble threshold step, anti-fog heated mirrors. Budget Tier: Ultra-Luxury",
    ),
    (
        "industrial-bachelor-bedroom",
        "Industrial Fair-Faced Concrete & Cognac Leather Loft Bedroom",
        "Industrial",
        "Bedroom",
        "Board-formed concrete headboard wall, matte black Crittall glass partition to walk-in dressing, warm smoked oak wide-plank floor, cognac leather headboard, wool rug",
        "60% #C8CBCC / #A6A9AB, 30% #4A372B / #2B2D2F, 10% #A86839 / #B87333",
        "2700K articulated matte black swing-arm reading sconces + warm under-bed perimeter LED + indirect curtain wash",
        "Acoustic blackout curtain behind Crittall glass ensures privacy and warmth; timber flooring prevents cold loft echo. Budget Tier: Mid-Range",
    ),
    (
        "organic-modern-spa-bathroom",
        "Organic Modern Arched Microcement & Travertine Spa Bath",
        "Organic Modern",
        "Bathroom/Spa",
        "Seamless warm-ivory waterproof microcement, curved arched walk-in shower entrance, solid carved travertine sink plinth, brushed bronze concealed mixer, organic-shaped mirror",
        "60% #F1ECE1 / #E4DCD0, 30% #C4B5A0 / #9E8B78, 10% #383431 / #6C6F5B",
        "2700K indirect arch-follow flexible LED + halo backlit organic mirror + IP67 recessed shower niche",
        "Curbless linear-drain shower with 2% floor fall; zero sharp tiled corners; warm spa serenity. Budget Tier: Luxury",
    ),
    (
        "modern-minimal-villa-facade",
        "Minimalist Floating White-Box & Glass Courtyard Villa Facade",
        "Minimalist",
        "Villa/Facade",
        "Pure matte architectural white stucco (RAL 9010), slimline anthracite aluminum floor-to-ceiling glazing (RAL 7016), basalt stone entry plinth, concealed rain gutters",
        "60% #F4F4F0 / #EAEAE6, 30% #C8C6C0 / #7F8285, 10% #141517",
        "3000K architectural linear LED tracing cantilevered soffit edges + subtle vertical entry slot glow",
        "Pure geometric interplay of cantilevered horizontal planes, recessed shaded glass courtyards, zero decorative clutter. Budget Tier: Luxury",
    ),
    (
        "tropical-modern-courtyard-living",
        "Tropical Modernism Breezeway Living & Koi Water Court",
        "Tropical Modernism",
        "Courtyard",
        "Honed grey basalt deck, cantilevered teak veranda roof, whitewashed concrete walls, decorative vent-block privacy screen, serene black-bottom reflecting koi pond",
        "60% #EFECE3 / #D8CFC0, 30% #7C5638 / #5A5D5C, 10% #2D523A / #2B6263",
        "2700K IP65 under-eave warm wash + low botanical uplights reflecting on still dark water",
        "Seamless indoor-outdoor cross ventilation reduces cooling demand dramatically; shaded deep verandas protect interiors. Budget Tier: Luxury",
    ),
    (
        "islamic-contemporary-spa-bathroom",
        "Islamic Contemporary Carved Limestone & Brass Sanctuary Bath",
        "Islamic Contemporary",
        "Bathroom/Spa",
        "Honed Galala & travertine stone slabs, arched shower niche with subtle geometric mosaic accent, walnut floating vanity, unlacquered brushed brass fixtures",
        "60% #EFECE2 / #DDD2C0, 30% #8D6B4E / #C4B5A0, 10% #B48A4E / #235A59",
        "2700K IP65 indirect arch lighting + contemporary brass sconce pair + IP67 sloped niche LED",
        "Continuous 30cm/180cm cementitious waterproofing, serene timeless materiality bridging heritage and modern luxury. Budget Tier: Luxury",
    ),
    (
        "scandinavian-nordic-bedroom",
        "Scandinavian Pale Pine & Soft Linen Calm Bedroom",
        "Scandinavian",
        "Bedroom",
        "Bleached pine/oak plank floor, matte off-white walls, pale oak headboard with integrated floating shelves, washed cotton & chunky wool throw, pale sage textile accent",
        "60% #F4F4F0 / #ECE9E2, 30% #D2BFA6 / #C5C7C4, 10% #B9BDAA / #97ACB5",
        "2700K fabric-shaded bedside pendants + warm reading wall lamps + soft sheer-curtain daylight",
        "Compact functional ergonomics with under-bed storage drawers, bright airy palette maximizing perceived room size. Budget Tier: Economic",
    ),
    (
        "biophilic-garden-bathroom",
        "Biophilic Skylit Limestone & Living-Plant Spa Bathroom",
        "Biophilic Design",
        "Bathroom/Spa",
        "Honed local limestone floors & shower walls, humidity-loving fern & pothos recessed planter wall beneath skylight, untreated teak bath duckboard, brushed bronze tapware",
        "60% #EFECE2 / #D6CEBF, 30% #A88A68 / #9BA08B, 10% #2F4F3E / #A86752",
        "Natural overhead skylight + 2700K-3500K CRI>=95 wet-rated downlights + dedicated plant grow light",
        "High-capacity silent exhaust fan (10 ACH) balances live plant humidity and prevents mold; waterproofed drained planter box. Budget Tier: Luxury",
    ),
    (
        "parametric-retail-concept-store",
        "Parametric CNC Birch-Rib Concept Retail Flagship",
        "Parametric/Fluid",
        "Retail",
        "Parametrically contoured CNC birch plywood ceiling & wall fins transitioning seamlessly into display shelves, microcement floor, recessed linear aluminum lighting",
        "60% #F4F5F6 / #E8EAEC, 30% #D3C2AA / #B8A48A, 10% #1E2226 / #D4AF6A",
        "3000K-3500K CRI>=95 spotlights nestled between timber fins (4:1 product contrast) + undulating LED shelf wash",
        "CNC-nested fabrication minimizes timber waste; integrated display pockets maintain uncluttered gallery sightlines. Budget Tier: Luxury",
    ),
    (
        "quiet-luxury-dining-room",
        "Quiet Luxury Sculptural Travertine & Smoked Oak Dining Room",
        "Quiet Luxury",
        "Reception/Living",
        "Solid honed travertine 8-pax dining table, tailored bouclé & walnut dining chairs, hand-plastered pearl-grey walls, bookmatched smoked oak bar cabinet, alabaster chandelier",
        "60% #EAE4D9 / #D4C8B8, 30% #6C5342 / #938476, 10% #9A7B4F / #3A2929",
        "2700K CRI>=95 dimmable alabaster linear pendant + 18-deg pin-spots highlighting table centerpiece",
        "100cm+ perimeter chair pull-out clearance, acoustic drapery & wool rug ensure intimate dining conversation. Budget Tier: Ultra-Luxury",
    ),
    (
        "sustainable-bioclimatic-office",
        "Sustainable Net-Zero Mass-Timber (CLT) & Louver Office",
        "Sustainable/Net-Zero",
        "Office",
        "Exposed cross-laminated timber (CLT) beams & ceiling deck, low-carbon AAC acoustic partitions, recycled PET acoustic felt, exterior motorized aluminum sun louvers",
        "60% #EFECE4 / #E1D9C9, 30% #B5946D / #A4876C, 10% #4E6E52 / #3D3635",
        "Maximized glare-free daylighting + 4000K >=130 lm/W circadian linear fixtures (UGR <= 19) with automated dimming",
        "Embodied carbon cut 45% via mass timber; operable night-flush ventilation windows and rooftop solar PV integration. Budget Tier: Luxury",
    ),
    (
        "new-classic-executive-office",
        "New Classic Walnut Paneling & Marble Executive Office",
        "New Classic",
        "Office",
        "Slender walnut & matte-greige wall paneling, herringbone oak flooring, leather-inlaid executive desk, Pietra Grey marble meeting table, brushed champagne brass",
        "60% #EFECE2 / #DDD3C3, 30% #ABA59B / #5E493A, 10% #C2A679 / #415A65",
        "3500K recessed anti-glare desk illumination + 3000K warm library shelf LED + dimmable lounge lighting",
        "Built-in acoustic credenza & concealed floor cable boxes preserve stately uncluttered authority for client meetings. Budget Tier: Luxury",
    ),
    (
        "contemporary-rooftop-terrace",
        "Contemporary Pergola Lounge & Outdoor Kitchen Roof Terrace",
        "Contemporary",
        "Landscape/Masterplan",
        "R11 slip-resistant 60x120 stone porcelain on pedestals, powder-coated anthracite bioclimatic louvered pergola, WPC timber accents, honed granite BBQ counter, Sunbrella cushions",
        "60% #DDD9CE / #C5BEB2, 30% #5A5550 / #8E6747, 10% #2E3234 / #4E6E52",
        "2700K IP65 integrated pergola louver LED + low planter uplights + warm under-counter BBQ glow",
        "Built over inverted waterproofed thermal roof sandwich (XPS + Bitumen membrane); positive 1.5% storm drainage away from doors. Budget Tier: Mid-Range",
    ),
    (
        "mediterranean-courtyard-cafe",
        "Mediterranean Olive-Tree Courtyard & Arched Bakery Cafe",
        "Mediterranean",
        "Cafe/F&B",
        "Whitewashed lime plaster arches, matte terracotta courtyard paving, mature olive trees in handmade clay urns, oak & woven-cord outdoor chairs, marble pastry counter",
        "60% #F1ECE1 / #E4D8C5, 30% #B66A4C / #7C5D43, 10% #667353 / #3F627A",
        "2700K warm festoon & wall-wash lanterns outdoors + 3000K CRI>=92 focused pastry display spots indoors",
        "Shaded pergola microclimate extends year-round Egyptian outdoor seating; durable washable courtyard surfaces. Budget Tier: Mid-Range",
    ),
    (
        "chinese-contemporary-boutique-hotel",
        "New Chinese Contemporary Zen Courtyard Boutique Hotel Lobby",
        "Chinese Contemporary",
        "Courtyard",
        "Grey slate paving, dark walnut colonnade with minimalist lattice screens, shallow black-stone reflecting pool, dramatic ink-veined marble arrival wall, single sculptural pine",
        "60% #F1EDE5 / #D8D5CE, 30% #4F392B / #595C5E, 10% #8F362C / #4F7465 / #B28D4E",
        "2700K serene water-reflection uplighting + minimalist bronze silk lanterns",
        "Axial framing and poetic restraint create immediate meditative sanctuary upon arrival from dense urban street. Budget Tier: Ultra-Luxury",
    ),
    (
        "parisian-master-bedroom",
        "Parisian Haussmann Molded Plaster & Velvet Master Suite",
        "Parisian Haussmann",
        "Bedroom",
        "Monochrome warm-white paneled walls & ceiling cornice, chevron oak parquet, low contemporary upholstered linen bed, marble fireplace mantel, antique brass mirror",
        "60% #F3F0EA / #E6E2D9, 30% #B9976B / #C8C5BE, 10% #202124 / #A8894D / #364958",
        "2700K sculpted glass pendant on plaster rose + ceramic bedside lamps + soft floor-kissing linen drapes",
        "Effortless Parisian layering mixing timeless 19th-century architectural bones with relaxed contemporary bedroom pieces. Budget Tier: Luxury",
    ),
    (
        "bauhaus-minimal-kitchen",
        "Bauhaus Functionalist Stainless & Matte White Grid Kitchen",
        "Bauhaus",
        "Kitchen",
        "Brushed stainless steel worktop & integrated sink, crisp matte RAL 9016 lacquered flat-panel cabinets, grey terrazzo floor, tubular chrome stools, primary-color utility accent",
        "60% #F3F5F4 / #DCDEDC, 30% #1E2022 / #B8BDC0, 10% #C0392B / #24528A / #D9A520",
        "3500K-4000K continuous linear architectural strip + precision opal glass task pendants",
        "Strict modular 60cm rational grid engineered around ergonomic workflow efficiency and hygienic wipe-clean surfaces. Budget Tier: Mid-Range",
    ),
    (
        "wabi-sabi-bathroom-sanctuary",
        "Wabi-Sabi Raw Limestone & Lime-Plaster Meditative Bath",
        "Wabi-Sabi",
        "Bathroom/Spa",
        "Hand-troweled waterproof clay-tone microcement, carved raw limestone monolith vanity, unlacquered aged bronze spout, rough-hewn wooden stool, linen towel accents",
        "60% #DDD3C2 / #C8BBA8, 30% #9D8F80 / #736457, 10% #4A3E36 / #2F2C29",
        "2400K-2700K soft wall-grazing skylight/cove revealing hand-troweled texture + dim warm sconce",
        "Zero chrome glare or machine-sharp grout grids; serene tactile imperfection backed by rigorous sub-surface waterproofing. Budget Tier: Luxury",
    ),
    (
        "brutalist-cultural-pavilion",
        "Brutalist Cantilevered Concrete & Skylight Cultural Pavilion",
        "Brutalist",
        "Parametric Pavilion",
        "Raw board-formed structural concrete monoliths, deep skylight light-cannons, honed dark basalt plaza floor, blackened steel pivot doors, warm oak auditorium lining",
        "60% #9C9E9D / #7D807F, 30% #3F4244 / #5C4C3E, 10% #EAE6DF / #8E4B32",
        "Dramatic daylight light-wells by day + 2700K-3000K architectural linear grazing along concrete coffers by night",
        "Sculptural civic permanence where daylight carves interior space; acoustic oak slats temper monumental concrete reverberation. Budget Tier: Ultra-Luxury",
    ),
    (
        "high-tech-parametric-atrium",
        "High-Tech Diagrid Steel & Glass Transit/Exhibition Atrium",
        "High-Tech",
        "Parametric Pavilion",
        "White-painted tubular steel diagrid space frame, triple Low-E fritted glass roof reducing solar gain, exposed tension rods, terrazzo concourse floor",
        "60% #D5D9DC / #EAECEF, 30% #383E42 / #2B2F33, 10% #1F5B8C / #D97724",
        "4000K high-bay structural-node architectural uplights + fritted natural daylight modulation",
        "Long-span column-free public hall celebrating structural efficiency, clear wayfinding color coding, and modular maintainability. Budget Tier: Ultra-Luxury",
    ),
    (
        "desert-modern-villa-pool",
        "Egyptian Desert Modern Villa & Zero-Edge Courtyard Pool",
        "Xeriscape/Desert Landscape",
        "Villa/Facade",
        "Sand-blasted Egyptian limestone plinth, textured desert-sand render, deep WPC shaded terrace, matte granite zero-edge lap pool, sculptural olive & palm xeriscape",
        "60% #E6DDD0 / #D8CBB8, 30% #B5A591 / #7B8C74, 10% #3D3635 / #264E54",
        "2700K IP65 architectural overhang wash + IP68 dark-tile pool glow + low-voltage desert flora uplighting",
        "Low horizontal desert silhouette minimizing wind/sand exposure while framing private oasis pool and shaded outdoor dining. Budget Tier: Luxury",
    ),
    (
        "contemporary-compact-apartment",
        "Contemporary Smart 120m2 Urban Apartment Living & Dining",
        "Contemporary",
        "Reception/Living",
        "60x120 matte warm-greige porcelain, fluted oak TV feature wall with concealed storage, matte taupe lacquer doors, washable textured fabric sectional",
        "60% #DDD9CE / #ECE8E0, 30% #8F8578 / #5A5550, 10% #2E3234 / #B08D57",
        "3000K slim recessed magnetic track + concealed 15cm perimeter cove + warm dining pendant",
        "Cost-smart Egyptian urban benchmark: clean circulation >= 100cm, concealed AC soffit drop 40cm with flush 60x60 hatch. Budget Tier: Economic",
    ),
    (
        "modern-compact-bathroom",
        "Contemporary Economic Walk-In Shower & Floating Vanity Bath",
        "Contemporary",
        "Bathroom/Spa",
        "60x120 matte light-stone porcelain floor & walls, waterproof HMR wood-look floating vanity, 10mm frameless tempered shower partition, wall-hung WC with concealed cistern",
        "60% #DDD9CE / #EAE6DE, 30% #8F8578 / #6E6860, 10% #2E3234",
        "3000K IP65 moisture-proof ceiling spots + backlit anti-fog LED mirror + IP67 shower niche strip",
        "Efficient 180x240cm apartment bathroom layout meeting Egyptian code >=1.5m2, 2% drain fall, 30cm/180cm waterproofing. Budget Tier: Economic",
    ),
    (
        "modern-executive-clinic-lab",
        "Modern Biophilic Dental & Implantology Center",
        "Medical Clinic",
        "Medical Clinic",
        "Seamless welded antibacterial vinyl in operatories, warm matte porcelain & slatted HPL oak in reception, non-porous Corian clinical cabinetry, double-glazed acoustic doors",
        "60% #F3F2EE / #EAECE8, 30% #C8CCB8 / #B9AD9E, 10% #5A7D8C / #2F4F3E",
        "Reception 3000K warm cove; Operatories 4500K CRI >= 95 shadow-free IP44 lighting (800-1000 lux)",
        "Dedicated central CSSD sterilization room, lead-lined X-ray bay, compressed-air/suction underfloor conduits, ADA accessible WC. Budget Tier: Luxury",
    ),
    (
        "minimalist-specialty-espresso-bar",
        "Minimalist Microcement & Brushed Steel Micro-Espresso Bar",
        "Specialty Cafe/F&B",
        "Cafe/F&B",
        "Monolithic brushed stainless steel coffee counter, seamless warm-grey microcement walls & bench, acoustic plaster ceiling, matte smoked oak tasting ledge",
        "60% #EAEAE6 / #D4D2CC, 30% #8F8D88 / #5C5B58, 10% #141517 / #B08D57",
        "3000K recessed trimless pin-spots highlighting stainless La Marzocco bar + diffused backlit menu panel",
        "Optimized 35m2 high-throughput urban micro-cafe footprint with linear queue clarity and zero wasted back-of-house space. Budget Tier: Economic",
    ),
    (
        "warm-minimalist-penthouse-kitchen",
        "Warm Minimalist Fluted Oak & Honed Limestone Show Kitchen",
        "Warm Minimalism",
        "Kitchen",
        "Fluted white oak island wrapped in honed Jura limestone, hidden dirty-kitchen pocket door, integrated matte beige lacquered tall bank, brushed bronze minimalist faucet",
        "60% #F1ECE1 / #DFD6C7, 30% #C8B8A2 / #A9957E, 10% #3D3635",
        "3000K linear plaster-in ceiling slot aligned with island + CRI>=92 warm shelf wash",
        "Dual show/grease-kitchen architecture ideal for luxury villas; whisper-quiet downdraft induction ventilation. Budget Tier: Ultra-Luxury",
    ),
    (
        "islamic-contemporary-boutique-hotel",
        "Islamic Contemporary Heritage Courtyard Boutique Hotel",
        "Islamic Contemporary",
        "Boutique Hotel",
        "Dry-fix Hashemi limestone, hand-carved oak mashrabiya balconies, honed marble courtyard fountain, artisanal brass & alabaster lanterns, commercial-grade linen & kilim textiles",
        "60% #EFECE2 / #D9CEBD, 30% #8D6B4E / #C4B5A0, 10% #B48A4E / #235A59 / #1E463B",
        "2700K CRI>=90 dimmable hospitality lighting casting poetic mashrabiya shadows across guest suites & cloisters",
        "Combines timeless regional Egyptian/Islamic soul with international 5-star acoustic STC-42 guestrooms & modern MEP. Budget Tier: Ultra-Luxury",
    ),
    (
        "coastal-sahel-beach-club",
        "Coastal Sahel Modern Beachfront Cabana & Sunset F&B Deck",
        "Coastal/Sahel Modern",
        "Cafe/F&B",
        "Marine-treated teak & bamboo shade pergolas, R11 honed travertine non-slip deck, limewashed curved bar plinth, marine SS 316 fixtures, washable off-white Sunbrella lounges",
        "60% #F1ECE1 / #E4DCCE, 30% #C4B5A0 / #B79B79, 10% #97ACB5 / #B77256",
        "2400K-2700K IP66 woven pendants + warm concealed step & bar toe-kick lighting preserving night sea views",
        "Engineered for harsh Mediterranean salt spray & wind; open unobstructed sightlines to shoreline and sunset horizon. Budget Tier: Luxury",
    ),
]


# Curated Wikimedia Commons queries spanning all 8 iconic global architectural style families
WIKIMEDIA_BUCKETS: list[dict[str, str]] = [
    {
        "query": "Alhambra Granada courtyard filetype:bitmap",
        "style": "Islamic Contemporary",
        "space_type": "Courtyard",
        "materials": "Carved limestone, marble columns, stucco arabesque, terracotta roof, reflecting water channel",
        "palette": "60% #E8DDD0 / #DFCBB9, 30% #B26E52 / #9C8870, 10% #B48A4E / #235A59",
        "lighting": "Natural courtyard daylight + warm 2700K evening colonnade grazing",
    },
    {
        "query": "Sultan Hassan Cairo filetype:bitmap",
        "style": "Neo-Mamluk/Mashrabiya",
        "space_type": "Courtyard",
        "materials": "Egyptian Hashemi limestone, marble ablaq stonework, bronze inlaid doors, carved wood",
        "palette": "60% #E5D9C3 / #D0BC9C, 30% #5B4030 / #9C8870, 10% #8A6D3B / #25435E",
        "lighting": "Natural open-court zenith daylight + suspended brass mishkat lamps (2700K)",
    },
    {
        "query": "Louvre Abu Dhabi filetype:bitmap",
        "style": "Islamic Contemporary",
        "space_type": "Parametric Pavilion",
        "materials": "Layered perforated geometric aluminum-steel dome, white architectural concrete galleries, seawater canal",
        "palette": "60% #EFECE2 / #F4F5F6, 30% #C4B5A0 / #8B9398, 10% #235A59 / #1E2226",
        "lighting": "Iconic Rain of Light solar perforation pattern filtering desert sun across white stone plazas",
    },
    {
        "query": "Barbican Estate London concrete filetype:bitmap",
        "style": "Brutalist",
        "space_type": "Villa/Facade",
        "materials": "Bush-hammered exposed structural concrete, cantilevered balconies, dark bronze glazing, brick plaza",
        "palette": "60% #9C9E9D / #7D807F, 30% #3F4244 / #5C4C3E, 10% #EAE6DF / #8E4B32",
        "lighting": "High-contrast natural daylight carving deep shadow reveals + warm 2700K terrace glow",
    },
    {
        "query": "Habitat 67 Montreal filetype:bitmap",
        "style": "Brutalist",
        "space_type": "Villa/Facade",
        "materials": "Precast modular concrete blocks, landscaped sky terraces, recessed glazing",
        "palette": "60% #9C9E9D / #B2B4B2, 30% #4A4D4E / #6B775C, 10% #EAE6DF",
        "lighting": "Direct solar geometry casting crisp architectural shadows across stacked modules",
    },
    {
        "query": "Barcelona Pavilion Mies van der Rohe filetype:bitmap",
        "style": "International Style",
        "space_type": "Parametric Pavilion",
        "materials": "Roman travertine, green Tinian marble, golden onyx wall, chrome cruciform columns, Low-E glass, water court",
        "palette": "60% #F3F5F4 / #D6C9B6, 30% #383E42 / #596B5E, 10% #141517 / #9B6B43",
        "lighting": "Filtered daylight + glowing backlit frosted glass light wall (3000K)",
    },
    {
        "query": "Villa Savoye Poissy filetype:bitmap",
        "style": "Modern",
        "space_type": "Villa/Facade",
        "materials": "White rendered reinforced concrete, slender pilotis columns, horizontal steel ribbon windows, roof solarium",
        "palette": "60% #F4F4F0 / #E6E8E6, 30% #5C6B5E / #9EA3A5, 10% #1C1E21 / #2B3A4A",
        "lighting": "Continuous horizontal ribbon daylighting + crisp functional interior lighting (3000K-3500K)",
    },
    {
        "query": "Bauhaus Dessau filetype:bitmap",
        "style": "Bauhaus",
        "space_type": "Office",
        "materials": "Curtain-wall steel-mullioned glazing, white smooth stucco, reinforced concrete frame, tubular steel",
        "palette": "60% #F3F5F4 / #DCDEDC, 30% #1E2022 / #B8BDC0, 10% #C0392B / #24528A / #D9A520",
        "lighting": "Abundant workshop curtain-wall daylight + iconic spherical opal glass fixtures",
    },
    {
        "query": "Pantheon Rome dome filetype:bitmap",
        "style": "Neoclassical",
        "space_type": "Reception/Living",
        "materials": "Coffered concrete dome, polychrome marble paving, Corinthian marble columns, porphyry accents",
        "palette": "60% #F1ECE1 / #DDD9CE, 30% #C5BEB2 / #8A6D56, 10% #B5945B / #2B3A4A",
        "lighting": "Zenith oculus sunbeam tracking classical symmetry + warm 2700K uplighting",
    },
    {
        "query": "Haussmann Paris facade filetype:bitmap",
        "style": "Parisian Haussmann",
        "space_type": "Villa/Facade",
        "materials": "Cut cream Lutetian limestone, wrought-iron continuous balconies, tall French windows, zinc mansard roof",
        "palette": "60% #F3F0EA / #E6E2D9, 30% #B9976B / #7E8388, 10% #202124 / #A8894D",
        "lighting": "Soft European daylight + warm 2700K interior window glow through tall French doors",
    },
    {
        "query": "Katsura Imperial Villa Kyoto filetype:bitmap",
        "style": "Japanese Zen/Machiyya",
        "space_type": "Courtyard",
        "materials": "Unpainted cypress timber frame, shoji paper screens, tatami modules, moss & stone stepping garden",
        "palette": "60% #EDE8DC / #D9C6A9, 30% #A8A397 / #8C775D, 10% #23211F / #4B5D45",
        "lighting": "Deep eaves filtering contemplative daylight + warm 2400K-2700K shoji lantern glow",
    },
    {
        "query": "Heydar Aliyev Center filetype:bitmap",
        "style": "Parametric/Fluid",
        "space_type": "Parametric Pavilion",
        "materials": "Double-curved white GFRC/GFRP panels over space-frame steel, sweeping recessed glass facade",
        "palette": "60% #F4F5F6 / #E6E8EB, 30% #C2C6CA / #8D949C, 10% #1E2226 / #D4AF6A",
        "lighting": "Fluid daylight gradients across white curves + concealed 3000K-4000K linear seam lighting",
    },
    {
        "query": "Guggenheim Bilbao filetype:bitmap",
        "style": "Deconstructivism",
        "space_type": "Parametric Pavilion",
        "materials": "Curved titanium cladding sheets, Spanish limestone blocks, structural glass atrium, reflecting water pool",
        "palette": "60% #E8EAEC / #C7CACD, 30% #8D9196 / #D2C3A8, 10% #34383C / #D4A359",
        "lighting": "Dynamic sunlight reflections off metallic titanium scales + warm 3000K atrium illumination",
    },
    {
        "query": "Oia Santorini architecture filetype:bitmap",
        "style": "Greek Cycladic",
        "space_type": "Villa/Facade",
        "materials": "Hand-plastered whitewashed masonry, curved organic vaults, local stone steps, Aegean blue accent domes",
        "palette": "60% #F6F4EF / #EFECE6, 30% #DDD3C2 / #BFB39F, 10% #2B6CB0 / #5A829E",
        "lighting": "High-albedo Mediterranean sunlight + warm 2700K dusk terrace & niche lighting",
    },
    {
        "query": "Minimalist living room interior filetype:bitmap",
        "style": "Warm Minimalism",
        "space_type": "Reception/Living",
        "materials": "Natural oak timber, smooth matte plaster, honed stone, floor-to-ceiling glazing, neutral linen",
        "palette": "60% #F1ECE1 / #D6CEBF, 30% #C8B8A2 / #B09E88, 10% #3D3635",
        "lighting": "Natural daylight balanced with warm 2700K-3000K concealed architectural cove lighting",
    },
    {
        "query": "Modern kitchen interior filetype:bitmap",
        "style": "Contemporary",
        "space_type": "Kitchen",
        "materials": "Matte handleless cabinetry, natural stone/quartz waterfall island, warm oak accents, concealed appliances",
        "palette": "60% #DDD9CE / #F0ECE4, 30% #8F8578 / #5A5550, 10% #2E3234 / #B08D57",
        "lighting": "3000K-4000K under-cabinet task lighting + sculptural linear island pendant",
    },
]

BAD_TITLE_KEYWORDS = (
    "map", "plan", "diagram", "logo", "coat of arms", "flag", "portrait", "bust",
    "stamp", "coin", "signature", "blueprint", "schema", "chart", "svg", "pdf",
)


def _clean_html(text: str) -> str:
    no_tags = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(no_tags)).strip()


def _slugify(text: str, max_len: int = 58) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", text.lower()).strip("_")
    return s[:max_len] or "arch_ref"


def _get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS designs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            style TEXT,
            space_type TEXT,
            materials TEXT,
            palette TEXT,
            lighting TEXT,
            notes TEXT,
            file_path TEXT UNIQUE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS designs_fts USING fts5(
            design_id UNINDEXED, title, style, space_type, materials, palette, lighting, notes
        );
    """)
    return conn


def _upsert_design(
    conn: sqlite3.Connection,
    title: str,
    style: str,
    space_type: str,
    materials: str,
    palette: str,
    lighting: str,
    notes: str,
    file_path: str,
    refresh: bool = False,
) -> str:
    existing = conn.execute("SELECT id FROM designs WHERE file_path = ?", (file_path,)).fetchone()
    if existing is not None:
        if not refresh:
            return "skipped"
        did = existing["id"]
        conn.execute(
            """UPDATE designs
               SET title=?, style=?, space_type=?, materials=?, palette=?, lighting=?, notes=?
               WHERE id=?""",
            (title, style, space_type, materials, palette, lighting, notes, did),
        )
        conn.execute("DELETE FROM designs_fts WHERE design_id = ?", (did,))
        conn.execute(
            """INSERT INTO designs_fts
               (design_id, title, style, space_type, materials, palette, lighting, notes)
               VALUES (?,?,?,?,?,?,?,?)""",
            (did, title, style, space_type, materials, palette, lighting, notes),
        )
        return "updated"

    cur = conn.execute(
        """INSERT INTO designs
           (title, style, space_type, materials, palette, lighting, notes, file_path)
           VALUES (?,?,?,?,?,?,?,?)""",
        (title, style, space_type, materials, palette, lighting, notes, file_path),
    )
    did = cur.lastrowid
    conn.execute(
        """INSERT INTO designs_fts
           (design_id, title, style, space_type, materials, palette, lighting, notes)
           VALUES (?,?,?,?,?,?,?,?)""",
        (did, title, style, space_type, materials, palette, lighting, notes),
    )
    return "inserted"


def seed_curated_cards(refresh: bool = False) -> dict[str, int]:
    conn = _get_conn()
    counts = {"inserted": 0, "updated": 0, "skipped": 0}
    try:
        for slug, title, style, space_type, materials, palette, lighting, notes in CURATED_WORLD_DESIGNS:
            fp = f"seed://world/{slug}"
            status = _upsert_design(
                conn, title, style, space_type, materials, palette, lighting, notes, fp, refresh=refresh
            )
            counts[status] += 1
        conn.commit()
        counts["total_db"] = conn.execute("SELECT COUNT(*) FROM designs").fetchone()[0]
    finally:
        conn.close()
    return counts


def _download_compressed_jpg(
    session: requests.Session,
    urls: list[str],
    dest: Path,
    max_dim: int = 1000,
) -> bool:
    for url in urls:
        if not url:
            continue
        for attempt in range(2):
            try:
                resp = session.get(url, headers=WIKIMEDIA_HEADERS, timeout=20)
                if resp.status_code == 429:
                    time.sleep(2.0 * (attempt + 1))
                    continue
                if resp.status_code != 200 or not resp.content:
                    break
                img = Image.open(io.BytesIO(resp.content))
                if img.width < 320 or img.height < 240:
                    break
                if max(img.width, img.height) > max_dim:
                    img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
                if img.mode != "RGB":
                    img = img.convert("RGB")
                dest.parent.mkdir(parents=True, exist_ok=True)
                img.save(str(dest), format="JPEG", quality=82, optimize=True)
                return True
            except Exception:
                break
    return False


def fetch_wikimedia_curated(limit: int = 25, delay_s: float = 0.55) -> dict[str, int]:
    """
    Politely query Wikimedia Commons API for open-license iconic architectural photos,
    save compressed local thumbnails (<=1000px JPG) in vault/design_refs/world_curated/,
    and link local path + attribution/source URL inside design_vault.db.
    Gracefully skips any offline/HTTP errors without aborting.
    """
    CURATED_REFS_DIR.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    conn = _get_conn()
    stats = {"downloaded": 0, "skipped_existing": 0, "failed": 0}
    seen_pages: set[str] = set()

    # Determine per-bucket quota so we achieve rich diversity across all 16 style buckets
    per_bucket = max(2, (limit + len(WIKIMEDIA_BUCKETS) - 1) // len(WIKIMEDIA_BUCKETS))

    try:
        for bucket in WIKIMEDIA_BUCKETS:
            if stats["downloaded"] + stats["skipped_existing"] >= limit:
                break

            time.sleep(delay_s)
            try:
                resp = session.get(
                    WIKIMEDIA_API,
                    params={
                        "action": "query",
                        "generator": "search",
                        "gsrsearch": bucket["query"],
                        "gsrnamespace": "6",
                        "gsrlimit": str(max(12, per_bucket * 4)),
                        "prop": "imageinfo",
                        "iiprop": "url|extmetadata|mime|size",
                        "iiurlwidth": "960",
                        "format": "json",
                    },
                    headers=WIKIMEDIA_HEADERS,
                    timeout=18,
                )
                if resp.status_code == 429:
                    time.sleep(2.5)
                    resp = session.get(
                        WIKIMEDIA_API,
                        params={
                            "action": "query",
                            "generator": "search",
                            "gsrsearch": bucket["query"],
                            "gsrnamespace": "6",
                            "gsrlimit": str(max(12, per_bucket * 4)),
                            "prop": "imageinfo",
                            "iiprop": "url|extmetadata|mime|size",
                            "iiurlwidth": "960",
                            "format": "json",
                        },
                        headers=WIKIMEDIA_HEADERS,
                        timeout=18,
                    )
                if resp.status_code != 200:
                    print(f"  [Wikimedia Warning] HTTP {resp.status_code} for '{bucket['query']}' — skipping.")
                    stats["failed"] += 1
                    continue
                payload = resp.json()
            except Exception as exc:
                print(f"  [Wikimedia Offline/Error] '{bucket['query']}': {exc}")
                stats["failed"] += 1
                continue

            pages = list((payload.get("query", {}).get("pages") or {}).values())
            pages.sort(key=lambda p: p.get("index", 999))

            bucket_added = 0
            for page in pages:
                if stats["downloaded"] + stats["skipped_existing"] >= limit or bucket_added >= per_bucket:
                    break
                raw_title = str(page.get("title", "")).strip()
                if not raw_title or raw_title in seen_pages:
                    continue
                seen_pages.add(raw_title)

                low_t = raw_title.lower()
                if any(bad in low_t for bad in BAD_TITLE_KEYWORDS):
                    continue

                infos = page.get("imageinfo") or []
                if not infos:
                    continue
                info = infos[0]
                mime = str(info.get("mime", "")).lower()
                if mime not in {"image/jpeg", "image/png", "image/webp"}:
                    continue
                if int(info.get("width", 0)) < 500 or int(info.get("height", 0)) < 350:
                    continue

                thumb_url = info.get("thumburl") or ""
                orig_url = info.get("url") or ""
                # Only fall back to original URL when reasonably sized (< 6MB)
                size_bytes = int(info.get("size", 0))
                cand_urls = [u for u in (thumb_url, orig_url if size_bytes <= 8_000_000 else "") if u]
                if not cand_urls:
                    continue

                clean_name = raw_title[5:] if raw_title.startswith("File:") else raw_title
                stem = Path(clean_name).stem
                filename = f"{_slugify(bucket['style'], 20)}_{_slugify(stem, 38)}.jpg"
                local_file = CURATED_REFS_DIR / filename
                rel_path = str(local_file.relative_to(ROOT)).replace("\\", "/")

                # Idempotency check
                already_db = conn.execute("SELECT 1 FROM designs WHERE file_path = ?", (rel_path,)).fetchone()
                if already_db and local_file.exists():
                    stats["skipped_existing"] += 1
                    bucket_added += 1
                    continue

                time.sleep(delay_s)
                if not local_file.exists():
                    ok = _download_compressed_jpg(session, cand_urls, local_file, max_dim=1000)
                    if not ok:
                        stats["failed"] += 1
                        continue

                ext = info.get("extmetadata") or {}
                artist = _clean_html((ext.get("Artist") or {}).get("value", ""))[:100] or "Wikimedia Commons Contributor"
                license_name = _clean_html((ext.get("LicenseShortName") or {}).get("value", "")) or "Open License"
                desc = _clean_html((ext.get("ImageDescription") or {}).get("value", ""))[:220]
                desc_url = info.get("descriptionurl") or info.get("url") or ""

                display_title = f"{stem.replace('_', ' ').strip()[:90]} ({bucket['style']})"
                notes = (
                    f"{desc + ' | ' if desc else ''}"
                    f"Budget Tier: Iconic Reference | "
                    f"Wikimedia Source: {desc_url} | License: {license_name} | Author: {artist}"
                )

                _upsert_design(
                    conn,
                    title=display_title,
                    style=bucket["style"],
                    space_type=bucket["space_type"],
                    materials=bucket["materials"],
                    palette=bucket["palette"],
                    lighting=bucket["lighting"],
                    notes=notes,
                    file_path=rel_path,
                    refresh=False,
                )
                conn.commit()
                stats["downloaded"] += 1
                bucket_added += 1
                print(f"  [Wikimedia {stats['downloaded']}/{limit}] Saved {rel_path} ({license_name})")

        stats["total_db"] = conn.execute("SELECT COUNT(*) FROM designs").fetchone()[0]
    finally:
        conn.close()
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed ARCH-OFFICE-OS World Designs Vault (design_vault.db)")
    parser.add_argument("--refresh", action="store_true", help="Update existing curated cards in-place")
    parser.add_argument("--fetch-wikimedia", action="store_true", help="Fetch real open-license photos from Wikimedia Commons API")
    parser.add_argument("--limit", type=int, default=25, help="Max Wikimedia photos to fetch (default: 25)")
    parser.add_argument("--delay", type=float, default=0.55, help="Polite throttling delay in seconds (default: 0.55)")
    args = parser.parse_args()

    res = seed_curated_cards(refresh=args.refresh)
    print(
        f"OK: Curated World Design Cards seeded -> "
        f"inserted={res['inserted']}, updated={res['updated']}, skipped={res['skipped']} | "
        f"total in design_vault.db = {res['total_db']}"
    )

    if args.fetch_wikimedia:
        wres = fetch_wikimedia_curated(limit=max(1, args.limit), delay_s=max(0.5, args.delay))
        print(
            f"OK: Wikimedia Commons fetch finished -> "
            f"downloaded={wres['downloaded']}, existing={wres['skipped_existing']}, "
            f"failed/skipped={wres['failed']} | total in design_vault.db = {wres['total_db']}"
        )


if __name__ == "__main__":
    main()
