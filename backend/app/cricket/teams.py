"""Fictional teams and players for the always-live demo match (no real teams or people).

Batting order = list order. Positions 6-10 are the five frontline bowlers (4 overs each).
"""

TEAMS: tuple[dict, dict] = (
    {
        "name": "Monsoon Mavericks",
        "short": "MON",
        "players": [
            "Aarav Kulkarni",
            "Ishaan Varma",
            "Kabir Sethi",
            "Dev Malhotra",
            "Arjun Rao",
            "Vihaan Chopra",
            "Reyansh Pillai",
            "Neel Bhattacharya",
            "Sahil Qureshi",
            "Tanmay Joshi",
            "Omkar Nair",
        ],
    },
    {
        "name": "Thar Falcons",
        "short": "THR",
        "players": [
            "Rudra Shekhawat",
            "Yash Mehra",
            "Aditya Bhandari",
            "Kunal Rathore",
            "Zubin Daruwala",
            "Pranav Iyer",
            "Harsh Solanki",
            "Ritvik Ghosh",
            "Manav Tiwari",
            "Siddharth Kaul",
            "Farhan Mirza",
        ],
    },
)

BOWLER_POSITIONS = (6, 7, 8, 9, 10)
