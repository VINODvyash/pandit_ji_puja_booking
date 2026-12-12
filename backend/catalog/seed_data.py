"""Starting catalog taken from the frontend. Prices, durations and package contents are PLACEHOLDERS:
edit them here and re-run `python manage.py seed --reset`, or change them through the admin API."""

_FULL_EXTRAS = ["Fresh flowers and garlands", "Chandan and roli", "Cotton cloth (vastra)", "Puja thali"]

ADD_ONS = [
    {"key": "flowers", "name": "Fresh flowers and garlands", "price": 300, "included_in_full": True},
    {"key": "chandan", "name": "Chandan and roli", "price": 150, "included_in_full": True},
    {"key": "cotton-cloth", "name": "Cotton cloth (vastra)", "price": 250, "included_in_full": True},
    {"key": "puja-thali", "name": "Puja thali", "price": 200, "included_in_full": True},
    {"key": "prasad", "name": "Prasad packets (51)", "price": 400, "included_in_full": False},
]


def _puja(slug, name, category, desc, minutes, label, price, materials, extra_cost, tags, order):
    return {
        "slug": slug, "name": name, "category": category, "description": desc,
        "duration_min": minutes, "duration_label": label, "base_price": price,
        "materials": materials, "tags": tags, "active": True, "sort_order": order,
        "packages": [
            {"key": "basic", "name": "Pandit Ji only", "price": price, "includes_materials": False,
             "includes": ["Pandit Ji and the full vidhi", "Mantra and aarti"],
             "note": "You arrange the puja samagri. A checklist is shared on WhatsApp."},
            {"key": "full", "name": "Full package (all samagri included)", "price": price + extra_cost,
             "includes_materials": True,
             "includes": ["Pandit Ji and the full vidhi", "Mantra and aarti", *materials, *_FULL_EXTRAS],
             "note": "Everything is brought to your place. Nothing to buy."},
        ],
        "add_ons": [dict(a) for a in ADD_ONS],
    }


PUJAS = [
    _puja("satyanarayan-katha", "Satyanarayan Katha", "puja",
          "Auspicious katha for prosperity and family well-being, performed on full moon or special occasions.",
          150, "2-3 hours", 2100,
          ["Kalash", "Coconut", "Moli", "Panchamrit", "Dry fruits", "Panch phal", "Ghee diya", "Laung elaichi", "Hawan samagri"],
          1500, ["katha", "purnima", "prosperity", "vishnu"], 1),
    _puja("griha-pravesh", "Griha Pravesh", "ritual",
          "House-warming ritual to invite peace and positive energy into a new home.",
          210, "3-4 hours", 3100,
          ["Navagraha yantra", "Kalash", "Gangajal", "Mango leaves", "Turmeric", "Rice", "Flowers", "Camphor", "Hawan samagri"],
          2200, ["housewarming", "new home", "vastu", "hawan"], 2),
    _puja("rudrabhishek", "Rudrabhishek", "ritual",
          "Abhishek of Lord Shiva with sacred offerings to remove obstacles and bring peace.",
          120, "2 hours", 2500,
          ["Bilva patra", "Milk, curd, honey, ghee, sugar", "Ganga jal", "Bhasma", "White flowers", "Rudra mantra book"],
          1200, ["shiva", "mahashivratri", "abhishek", "monday"], 3),
    _puja("navratri-puja", "Navratri Puja (Daily/Complete)", "puja",
          "Nine-day worship of Goddess Durga, available as a single day or the complete set.",
          180, "Custom", 5100,
          ["Durga idol or photo", "Kumkum", "Akshat", "Nariyal", "Panchmeva", "Deepak", "Hawan samagri"],
          3000, ["durga", "navratri", "devi", "nine days"], 4),
    _puja("marriage-puja", "Vivah Puja (Pre/Post)", "ritual",
          "Vedic wedding rituals including pre-wedding and post-wedding ceremonies.",
          480, "Half/Full day", 11000,
          ["Mandap setup", "Samidha", "Havan kund", "Haldi kumkum", "Akshat", "Kalasas", "Fruits and sweets"],
          9000, ["wedding", "vivah", "marriage", "sanskar"], 5),
]

FESTIVALS = [
    "Makar Sankranti", "Mahashivratri", "Holi", "Navratri", "Ganesh Chaturthi",
    "Dussehra", "Diwali", "Chhath Puja", "Guru Purnima",
]
