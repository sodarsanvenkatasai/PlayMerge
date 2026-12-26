"""Optional handout builder. Run after browser_test.py with ReportLab and Segoe UI."""

from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

root = Path(__file__).resolve().parent.parent
for name, face in [("UI", "segoeui"), ("Bold", "segoeuib"), ("Code", "consola")]:
    pdfmetrics.registerFont(TTFont(name, "C:/Windows/Fonts/" + face + ".ttf"))
W, H = A4
cv = Canvas(str(root / "PlayMerge-Testing-Guide.pdf"), pagesize=A4)
cv.setTitle("PlayMerge | Local testing guide")
ink = "#101d41"
blue = "#2344d4"
dim = "#465572"


def txt(x, y, s, font="UI", size=11, color=ink):
    cv.setFillColor(HexColor(color))
    cv.setFont(font, size)
    cv.drawString(x, H - y, s)


def block(x, y, s, width=493, size=11, font="UI", color=dim):
    for line in simpleSplit(s, font, size, width):
        txt(x, y, line, font, size, color)
        y += size * 1.45
    return y


def page(n, label, title, subtitle):
    cv.setFillColor(HexColor("#0b1b4a"))
    cv.rect(0, H - 57, W, 57, fill=1, stroke=0)
    txt(40, 36, "PlayMerge", "Bold", 18, "#ffda51")
    txt(330, 35, label, "Bold", 10, "#ffffff")
    txt(40, 104, title, "Bold", 26)
    block(40, 130, subtitle, 508)
    cv.setStrokeColor(HexColor("#dfe5f3"))
    cv.line(40, 49, W - 40, 49)
    txt(40, 814, "PLAYMERGE     /     LOCAL TESTING GUIDE", "Bold", 9, blue)
    txt(524, 814, f"{n} / 4", "Bold", 10)


def pic(name, x, y, w):
    img = ImageReader(str(root / ".qa" / (name + ".png")))
    a, b = img.getSize()
    max_height = {"desktop": 501, "host": 360, "ledger": 351, "join": 610}[name]
    width = min(w, max_height * a / b)
    x += (w - width) / 2
    w = width
    h = w * b / a
    cv.drawImage(img, x, H - y - h, w, h)
    cv.setStrokeColor(HexColor("#dfe5f3"))
    cv.rect(x, H - y - h, w, h, stroke=1)


def step(x, y, title, body, width=493):
    txt(x, y, title, "Bold", 13, blue)
    return block(x, y + 19, body, width)


def command(y, s):
    cv.setFillColor(HexColor("#edf2ff"))
    cv.roundRect(40, H - y - 33, 514, 33, 6, fill=1, stroke=0)
    txt(51, y + 21, s, "Code", 10.5)


page(
    1,
    "01    /    GET STARTED",
    "Run your cricket website",
    "Use the six built-in games to practise. All sample accounts use the local password PitchDemo!42. Dates in the screenshots are examples.",
)
pic("desktop", 40, 171, 513)
txt(41, 698, "1   Open Desktop → cricket and double-click START.cmd.", "Bold", 13, blue)
txt(41, 720, "Leave the console open. Click the link below if your browser does not open.")
txt(41, 744, "http://127.0.0.1:8765/matches/", "Bold", 12, blue)
cv.linkURL("http://127.0.0.1:8765/matches/", (40, H - 750, 300, H - 726))
txt(41, 771, "2   Sign in as captain. Open My games and choose Madhapur Turf.", "Bold", 12)
cv.showPage()
page(
    2,
    "02    /    HOST AND PLAYERS",
    "Fill the four open spots",
    "The host has paid ₹2,000 for a ten-player turf. Six players are already in the group. Three requests arrive for groups of three, two and two.",
)
pic("host", 40, 171, 514)
step(
    40,
    554,
    "1   Invite both pairs as captain",
    "Choose Invite suggested groups. The two pairs can fill all four places together. Sending invitations leaves the confirmed count at six.",
)
step(
    40,
    628,
    "2   Book two places as meera",
    "Open a private browser window. Sign in with PitchDemo!42 and open the invitation under My games. Check the group size of two, accept the price cap and confirm. Expect eight players and ₹500 for the pair.",
)
step(
    40,
    718,
    "3   Repeat as arjun",
    "Use the username menu to sign out of the private window. Sign in as arjun and confirm two more places. Expect ten players and ₹400 for each pair.",
)
cv.showPage()
page(
    3,
    "03    /    VERIFY THE RESULT",
    "Check bookings and costs",
    "The phone view shows the first pair’s estimate. Each player agrees to a maximum contribution. The final amount depends on who is still playing at cutoff.",
)
pic("join", 40, 167, 144)
step(
    207,
    185,
    "1   Check the quote",
    "With six players and two new arrivals, ₹2,000 ÷ 8 gives ₹250 each. Meera’s two places cost ₹500 at this point.",
    342,
)
step(
    207,
    287,
    "2   Release a whole group",
    "After both pairs have joined, select Leave match as arjun. Confirm the action. The count returns to eight and both places reopen.",
    342,
)
step(
    207,
    397,
    "3   Join again",
    "Choose two spots and confirm. The ten players now owe ₹200 each. Check the host view and refresh the search list. Full games leave the list.",
    342,
)
step(
    207,
    509,
    "4   Test simultaneous joins separately",
    "Double-click TEST.cmd. The PostgreSQL tests submit two groups of three for four places. Only one group can succeed. The suite also tests two pairs and duplicate requests.",
    342,
)
step(
    207,
    636,
    "5   Try creating a match",
    "Select Host a match. Enter the venue, full address and gate, tomorrow from 18:00 to 20:00 IST, ten total players, six existing players and ₹2,000. Publish and open the link in a second browser profile. Book a spot to try Message host and Google Maps.",
    342,
)
cv.showPage()
page(
    4,
    "04    /    SETTLEMENT",
    "Finish the demo",
    "Open PowerShell in Desktop → cricket. This command ends and locks the chosen sample game immediately. Use the number from its URL if different from 1.",
)
command(162, r".\.venv\Scripts\python.exe manage.py demo_settle 1")
pic("ledger", 40, 211, 514)
step(
    40,
    584,
    "1   Record the two sample payments",
    "As captain, open the match and choose View settlement. Expect ₹800 outstanding. Mark each ₹400 received, checking that the balance drops to ₹400 and then ₹0. This records an offline payment. No money moves.",
)
step(
    40,
    674,
    "2   Choose Finish match and check History",
    "A guest can see only their own share. Stop the app with Ctrl+C in its console. To add six new games without erasing history, run the command below.",
)
command(731, r".\.venv\Scripts\python.exe manage.py seed_demo --fresh")
txt(40, 783, "See TESTING.md for the complete checklist and troubleshooting.", "Bold", 10, blue)
cv.showPage()
cv.save()
