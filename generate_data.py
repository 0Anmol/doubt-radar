"""Generate a realistic *synthetic* dataset of student doubts for a JEE/NEET prep app.

Writes:
  data/doubts_raw.csv      - what the product actually logs (no labels)
  data/ground_truth.csv    - the true labels, used only to evaluate the AI classifier

The data is fake but shaped like real doubt-solving traffic, with a few patterns
planted in it (night-time backlog, slow replies to Hinglish doubts, tech issues
going unresolved) so the analysis has something to find.
"""
import csv
import math
import random
from datetime import datetime, timedelta

random.seed(42)
N = 600

# (subject, chapter, doubt_type, language, text)
T = [
    # Physics
    ("Physics", "Rotational Motion", "Concept", "English", "Why is torque zero about the point of contact when a ball rolls without slipping?"),
    ("Physics", "Rotational Motion", "Numerical", "English", "In Q14 of the DPP, how do I find the angular acceleration of the disc? I get 2g/3R but the answer is g/3R."),
    ("Physics", "Rotational Motion", "Concept", "Hinglish", "Sir moment of inertia axis badalne pe kyu change hota hai, mass toh same hai na?"),
    ("Physics", "Rotational Motion", "Numerical", "Hinglish", "Rolling wale question me friction ki direction kaise decide kare? Q7 me answer ulta aa raha hai."),
    ("Physics", "Electrostatics", "Concept", "English", "Why is the electric field inside a conductor zero but the potential is not zero?"),
    ("Physics", "Electrostatics", "Numerical", "Hinglish", "Capacitor me dielectric partially dala hai, equivalent capacitance kaise nikalu?"),
    ("Physics", "Kinematics", "Numerical", "English", "For projectile on an inclined plane, should I take axes along the incline? Stuck on module Q22."),
    ("Physics", "Kinematics", "Concept", "Hinglish", "Relative velocity me rain-man wale questions samajh nahi aa rahe, concept dobara bata do."),
    ("Physics", "Current Electricity", "Numerical", "English", "How do I solve the Wheatstone bridge question when the galvanometer is not balanced?"),
    # Chemistry
    ("Chemistry", "Chemical Bonding", "Concept", "English", "Why does BF3 act as a Lewis acid even though boron has 3 bonds?"),
    ("Chemistry", "Chemical Bonding", "Concept", "Hinglish", "Hybridisation of XeF4 kaise nikale? Lone pair count me confusion hai."),
    ("Chemistry", "Organic - GOC", "Concept", "English", "Why is the carbocation at the benzylic position more stable than a tertiary one?"),
    ("Chemistry", "Organic - GOC", "Concept", "Hinglish", "Inductive effect aur resonance dono ho toh kaun dominate karega? Example ke saath batao."),
    ("Chemistry", "Mole Concept", "Numerical", "English", "Limiting reagent question: 5 g H2 and 32 g O2, how much water forms? I'm getting 40 g."),
    ("Chemistry", "Mole Concept", "Numerical", "Hinglish", "Molarity aur molality wale question me density kab use karni hai?"),
    ("Chemistry", "Chemical Equilibrium", "Numerical", "English", "How do I find Kp from Kc when delta n is negative? Q9 of the sheet."),
    ("Chemistry", "Chemical Equilibrium", "Concept", "Hinglish", "Le Chatelier principle me inert gas add karne pe kya hota hai constant pressure pe?"),
    # Maths
    ("Maths", "Calculus - Limits", "Numerical", "English", "How to evaluate lim x->0 (sin x - x)/x^3 without L'Hospital?"),
    ("Maths", "Calculus - Limits", "Concept", "Hinglish", "0/0 form me L'Hospital kab lagana allowed hai aur kab nahi?"),
    ("Maths", "Calculus - Integration", "Numerical", "English", "Integration by parts on e^x sin x keeps looping. How do I finish it?"),
    ("Maths", "Calculus - Integration", "Numerical", "Hinglish", "Definite integral ki property king wali kab use kare? Q31 me samajh nahi aaya."),
    ("Maths", "Probability", "Numerical", "English", "Bayes theorem question with 3 urns, my answer is 2/7 but the key says 4/9."),
    ("Maths", "Probability", "Concept", "Hinglish", "Independent aur mutually exclusive events me kya difference hai?"),
    ("Maths", "Complex Numbers", "Concept", "English", "Why does multiplying by i rotate a complex number by 90 degrees?"),
    # Biology
    ("Biology", "Genetics", "Concept", "English", "What is the difference between incomplete dominance and codominance? Examples please."),
    ("Biology", "Genetics", "Numerical", "Hinglish", "Dihybrid cross ka ratio 9:3:3:1 kaise aata hai, Punnett square samjha do."),
    ("Biology", "Human Physiology", "Concept", "English", "Why does oxygen dissociation curve shift right during exercise?"),
    ("Biology", "Human Physiology", "Concept", "Hinglish", "Nephron me counter current mechanism kya hota hai? NCERT line samajh nahi aayi."),
    ("Biology", "Cell Biology", "Concept", "English", "Is the nucleolus membrane-bound? My notes and NCERT say different things."),
    # Not academic
    ("Not academic", "Other", "Exam strategy", "English", "I have 3 months left for JEE Main. Should I focus on PYQs or finish the backlog first?"),
    ("Not academic", "Other", "Exam strategy", "Hinglish", "Mock test me 120 aa rahe hai, 180+ kaise jaye? Time management problem hai."),
    ("Not academic", "Other", "Exam strategy", "English", "How many hours should I give to Biology daily for NEET with school going on?"),
    ("Not academic", "Other", "Platform/Tech issue", "English", "The lecture video keeps buffering at 480p even on wifi. Can't watch today's class."),
    ("Not academic", "Other", "Platform/Tech issue", "Hinglish", "Test submit nahi ho raha, last 10 min me app crash ho gaya. Marks aayenge kya?"),
    ("Not academic", "Other", "Platform/Tech issue", "English", "PDF notes for yesterday's class are not downloading, says file not found."),
    ("Not academic", "Other", "Content error", "English", "Answer key for DPP 12 Q5 is wrong, option C is correct, not B. Please check."),
    ("Not academic", "Other", "Content error", "Hinglish", "Lecture 14 me sir ne formula galat likha hai board pe, 1/2 missing hai."),
]

# Relative frequency of each template (rotational motion + organic spike on purpose)
W = [4, 4, 3, 3, 3, 3, 3, 3, 2, 3, 3, 4, 4, 3, 3, 2, 2, 3, 2, 3, 2, 3, 2, 1, 3, 2, 3, 2, 2, 2, 2, 1, 3, 2, 2, 2, 2]

BASE_MIN = {"Concept": 22, "Numerical": 40, "Exam strategy": 30, "Platform/Tech issue": 95, "Content error": 130}
RESOLVE_P = {"Concept": 0.94, "Numerical": 0.9, "Exam strategy": 0.88, "Platform/Tech issue": 0.58, "Content error": 0.5}
BATCHES = ["JEE 2027", "NEET 2027", "Class 11 Foundation"]
CHANNELS = ["App doubt section", "Live class chat", "WhatsApp"]
HOURS = list(range(24))
HOUR_W = [3, 2, 1, 0.5, 0.2, 0.2, 0.5, 1, 1.5, 2, 2, 2, 2.5, 3, 3.5, 4, 5, 6, 7, 8, 9, 9, 8, 6]

start = datetime(2026, 10, 5)
raw, truth = [], []
for i in range(1, N + 1):
    subj, chap, dtype, lang, text = random.choices(T, weights=W)[0]
    batch = "NEET 2027" if subj == "Biology" else random.choice(BATCHES[:1] + BATCHES[2:]) if subj == "Maths" else random.choice(BATCHES)
    hour = random.choices(HOURS, weights=HOUR_W)[0]
    ts = start + timedelta(days=random.randint(0, 27), hours=hour, minutes=random.randint(0, 59))
    night = hour >= 22 or hour < 6
    mins = BASE_MIN[dtype] * (1.7 if night else 1) * (1.5 if lang == "Hinglish" else 1)
    mins = round(mins * math.exp(random.gauss(0, 0.45)))
    resolved = random.random() < RESOLVE_P[dtype]
    if resolved:
        rating = 5 if mins < 25 else 4 if mins < 60 else random.choice([3, 4]) if mins < 120 else random.choice([2, 3])
    else:
        rating = random.choice([1, 1, 2])
    if random.random() < 0.3:
        rating = ""  # many students never rate
    did = f"D{i:04d}"
    raw.append({
        "doubt_id": did, "created_at": ts.strftime("%Y-%m-%d %H:%M"), "student_id": f"S{random.randint(1, 140):04d}",
        "batch": batch, "channel": random.choice(CHANNELS), "doubt_text": text,
        "first_response_minutes": mins, "resolved": str(resolved).lower(), "rating": rating,
    })
    truth.append({"doubt_id": did, "subject": subj, "chapter": chap, "doubt_type": dtype, "language": lang})

raw.sort(key=lambda r: r["created_at"])
# Renumber so IDs follow time order
truth_by_id = {t["doubt_id"]: t for t in truth}
truth = []
for n, r in enumerate(raw, 1):
    t = truth_by_id[r["doubt_id"]]
    r["doubt_id"] = t["doubt_id"] = f"D{n:04d}"
    truth.append(t)
for path, rows in (("data/doubts_raw.csv", raw), ("data/ground_truth.csv", truth)):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
print(f"Wrote {N} doubts to data/doubts_raw.csv and labels to data/ground_truth.csv")
