"""Demo inventory for the sandbox provider. Every item here is invented."""

from sqlalchemy import func, select

from anu.core.db import Item

CATEGORIES = {
    "groceries": "Groceries",
    "health": "Health",
    "fashion": "Fashion",
    "electronics": "Electronics",
    "home": "Home",
    "flights": "Flights",
    "trains": "Trains",
    "hotels": "Hotels",
    "cabs": "Cabs",
    "dining": "Dining",
    "events": "Events",
    "doctors": "Doctors",
    "services": "Home services",
}

# category: [(title, description, price in rupees, unit, rating)]
PRODUCTS = {
    "groceries": [
        ("Basmati rice 5 kg", "Aged long-grain rice", 649, "bag", 4.5),
        ("Whole wheat atta 10 kg", "Stone-ground chapati flour", 465, "bag", 4.4),
        ("Toor dal 1 kg", "Unpolished split pigeon peas, lentils", 168, "pack", 4.3),
        ("Cow milk 1 L", "Pasteurised full-cream milk", 68, "carton", 4.6),
        ("Farm eggs, 12", "Free-range brown eggs", 132, "tray", 4.4),
        ("Fresh paneer 200 g", "Soft cottage cheese", 95, "pack", 4.5),
        ("Bananas, 6", "Ripe robusta bananas, fruit", 48, "bunch", 4.2),
        (
            "Seasonal vegetable box 4 kg",
            "Onion, tomato, potato, greens",
            299,
            "box",
            4.3,
        ),
        ("Cold-pressed groundnut oil 1 L", "Cooking oil", 285, "bottle", 4.5),
        ("Filter coffee powder 500 g", "80/20 chicory blend", 340, "pack", 4.7),
        ("Assam tea 500 g", "Strong CTC leaf for chai", 275, "pack", 4.5),
    ],
    "health": [
        ("Digital thermometer", "Fever check in 10 seconds", 229, "each", 4.4),
        ("Vitamin C tablets, 60", "Chewable daily supplement", 320, "bottle", 4.2),
        ("First-aid kit", "Bandages, antiseptic, gauze and tape", 499, "kit", 4.6),
        ("Blood pressure monitor", "Automatic upper-arm cuff", 1799, "each", 4.4),
        ("ORS sachets, 10", "Oral rehydration salts", 190, "box", 4.7),
        ("Sunscreen SPF 50", "Light daily sunscreen, 80 g", 449, "tube", 4.3),
    ],
    "fashion": [
        ("Cotton kurta, men", "Handloom, straight fit, sizes S-XXL", 1199, "each", 4.3),
        ("Linen shirt", "Breathable, regular fit, sizes S-XXL", 1499, "each", 4.4),
        ("Slim jeans", "Stretch denim, sizes 28-40", 1899, "pair", 4.2),
        ("Block-print saree", "Mulmul cotton with blouse piece", 2499, "each", 4.6),
        ("Running shoes", "Cushioned daily trainers, sizes 5-12", 3299, "pair", 4.5),
        ("Rain jacket", "Waterproof, packs into its pocket", 1799, "each", 4.3),
        ("Wool shawl", "Hand-woven winter wrap", 2199, "each", 4.7),
    ],
    "electronics": [
        ("Wireless earbuds", "Noise cancelling, 30 h battery", 2999, "pair", 4.3),
        ("65 W USB-C charger", "Charges a laptop and phone", 1899, "each", 4.6),
        ("Power bank 20000 mAh", "Two-way fast charging", 1999, "each", 4.4),
        ("Mechanical keyboard", "Hot-swap, 75% layout, wireless", 4999, "each", 4.5),
        (
            "27-inch 4K monitor",
            "IPS panel, USB-C, height adjustable",
            24999,
            "each",
            4.5,
        ),
        ("5G phone 128 GB", "6.5-inch AMOLED, 5000 mAh smartphone", 17999, "each", 4.2),
        ("14-inch laptop", "16 GB memory, 512 GB SSD, 1.3 kg", 54999, "each", 4.4),
        ("Smart LED bulb, 2", "Dimmable, voice control", 899, "pack", 4.1),
    ],
    "home": [
        ("Steel cookware set", "Kadhai, saucepan and tawa", 3499, "set", 4.5),
        ("Mixer grinder 750 W", "Three jars, five-year motor", 3799, "each", 4.4),
        (
            "Cotton bedsheet, double",
            "300 thread count, 2 pillow covers",
            1299,
            "set",
            4.3,
        ),
        ("Desk lamp", "Warm to cool light, clamp base", 1199, "each", 4.5),
        ("Study chair", "Mesh back, lumbar support, office chair", 6999, "each", 4.2),
        ("Water bottle 1 L", "Insulated steel, 24 h cold", 799, "each", 4.6),
        ("Laundry detergent 4 kg", "Front and top load", 620, "pack", 4.4),
    ],
}

SERVICES = {
    "cabs": [
        ("Airport transfer, sedan", "Up to 40 km, 4 seats, taxi", 999, "ride", 4.4),
        ("Airport transfer, SUV", "Up to 40 km, 6 seats, taxi", 1499, "ride", 4.5),
        ("City cab, 8 hours", "80 km included, with driver", 2199, "day", 4.4),
        ("Outstation cab", "One day, 250 km included", 3999, "day", 4.3),
    ],
    "dining": [
        ("Table: Copper Lantern", "North Indian, Bengaluru, dinner", 500, "guest", 4.5),
        (
            "Table: Tamarind Court",
            "South Indian thali, Chennai, lunch",
            350,
            "guest",
            4.6,
        ),
        ("Table: Harbour & Salt", "Seafood, Mumbai, dinner", 800, "guest", 4.4),
        ("Table: Olive Terrace", "Italian, Delhi, dinner", 750, "guest", 4.3),
    ],
    "events": [
        (
            "Movie ticket, evening show",
            "Recliner seat, Bengaluru cinema",
            380,
            "seat",
            4.3,
        ),
        ("Stand-up comedy night", "Two-hour show, Mumbai", 699, "seat", 4.5),
        ("Indie music festival", "Day pass, Delhi concert", 1999, "pass", 4.6),
        ("Cricket match, east stand", "T20 league, Chennai", 1500, "seat", 4.7),
    ],
    "doctors": [
        (
            "General physician, video",
            "20-minute online consultation",
            499,
            "visit",
            4.6,
        ),
        ("Dermatologist, clinic", "Skin consultation, Bengaluru", 900, "visit", 4.5),
        ("Dentist check-up", "Cleaning and X-ray, Delhi", 1200, "visit", 4.4),
        ("Physiotherapist at home", "45-minute session", 850, "visit", 4.7),
    ],
    "services": [
        ("Home deep cleaning, 2 BHK", "Three cleaners, five hours", 3299, "visit", 4.4),
        ("AC service", "Filter, coil and gas check", 599, "unit", 4.5),
        ("Plumber visit", "Diagnosis and first hour", 349, "visit", 4.2),
        ("Electrician visit", "Diagnosis and first hour", 349, "visit", 4.3),
        ("Haircut at home", "Unisex, trained stylist, salon", 499, "person", 4.5),
    ],
}

CITIES = ["Delhi", "Mumbai", "Bengaluru", "Chennai", "Goa", "Jaipur"]
AIRLINES = ["SkyKite", "BlueHeron Air"]
STAYS = [
    ("Marigold Inn", "Budget room, breakfast included", 1899, 4.1),
    ("The Banyan House", "Boutique room, central, pool", 4499, 4.6),
]


def build_items() -> list[Item]:
    items: list[Item] = []

    def add(category, kind, title, text, rupees, unit, rating, capacity, **attrs):
        number = sum(i.category == category for i in items) + 1
        items.append(
            Item(
                id=f"{category}-{number}",
                category=category,
                kind=kind,
                title=title,
                description=text,
                price=rupees * 100,
                unit=unit,
                rating=rating,
                capacity=capacity,
                attrs=attrs,
            )
        )

    for category, rows in PRODUCTS.items():
        for title, text, price, unit, rating in rows:
            add(category, "product", title, text, price, unit, rating, 200)
    for category, rows in SERVICES.items():
        for title, text, price, unit, rating in rows:
            add(category, "booking", title, text, price, unit, rating, 20)

    for i, origin in enumerate(CITIES):
        for j, to in enumerate(CITIES):
            if origin == to:
                continue
            gap = abs(i - j)
            route = {"from": origin, "to": to}
            for n, airline in enumerate(AIRLINES):
                depart = f"{(6 + 9 * n + gap) % 24:02d}:{(i * 10) % 60:02d}"
                add(
                    "flights",
                    "booking",
                    f"{airline}: {origin} to {to}",
                    f"Economy, departs {depart}, 15 kg bag included",
                    3200 + 450 * gap + 380 * n,
                    "seat",
                    4.1 + 0.3 * n,
                    60,
                    depart=depart,
                    **route,
                )
            add(
                "trains",
                "booking",
                f"Express train: {origin} to {to}",
                "AC 3-tier, departs 20:15, bedding included",
                1150 + 210 * gap,
                "berth",
                4.2,
                64,
                depart="20:15",
                **route,
            )
    for city in CITIES:
        for name, text, price, rating in STAYS:
            title = f"{name}, {city}"
            add(
                "hotels",
                "booking",
                title,
                text,
                price,
                "room per night",
                rating,
                12,
                city=city,
            )
    return items


async def seed(db):
    async with db.write() as s:
        if not await s.scalar(select(func.count()).select_from(Item)):
            s.add_all(build_items())
