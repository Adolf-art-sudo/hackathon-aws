"""The ONE definition of the SAMPLE demo day. Used by demo_reset.py (seeds the database) and make_demo_images.py
(renders DemoPay screenshots that match it). Everything here is made up: fictional people, fictional wallet
"DemoPay", fictional phone numbers (03000000xxx), fictional transaction IDs."""

SHOP_NAME = "Haffi General Store (SAMPLE)"
SHOP_PHONE = "0300-0000000"

# Six payments already confirmed during the demo day (each claimed by a PAKKA check).
# (txn_id, amount, sender, sender_number, helper_id, helper_name, minutes_ago)
PAKKA = [
    ("840217395101", 1800, "Imran Saleem", "03000000011", "bilal", "Bilal", 215),
    ("840217395102", 750, "Sana Javed", "03000000012", "usman", "Usman", 185),
    ("840217395103", 3200, "Kamran Ali", "03000000013", "bilal", "Bilal", 150),
    ("840217395104", 640, "Hira Baig", "03000000014", "bilal", "Bilal", 120),
    ("840217395105", 5400, "Zainab Tariq", "03000000015", "usman", "Usman", 90),
    ("840217395106", 950, "Faisal Mehmood", "03000000016", "bilal", "Bilal", 60),
]

# Received but never presented as a check yet (the "payment with no check" line in the owner's hisaab).
NO_CHECK = ("840217395201", 1200, "Nadia Hussain", "03000000021", 45)

# "Will be received within 30 minutes": announced, not credited. Kacha. (txn, amount, sender, number, minutes_ago)
KACHA_PENDING = ("840217395301", 20000, "Demo Traders", "03000000031", 12)

# A helper's screenshot with an unreadable reference matched on amount + time + sender: PROBABLE, owner confirms.
# The payment really did arrive (status unused); the owner decides whether this screenshot is that payment.
PROBABLE = {"payment": ("840217395401", 4000, "Ayesha Noor", "03000000041", 26), "helper_id": "usman",
            "helper_name": "Usman", "check_minutes_ago": 24}

# A customer the helper let go without confirmation ("rush"); has a SAMPLE WhatsApp number for the reminder flow.
UNPAID_RELEASE = {"amount": 3500, "txn_id": "840217395501", "sender": "Bilal Ahmed", "sender_number": "03000000051",
                  "customer_phone": "03000000001", "helper_id": "bilal", "helper_name": "Bilal", "minutes_ago": 40,
                  "reason": "rush"}

# Live-demo screenshots (samples/demo/). Each matches the data above, except where noted.
DEMO_IMAGES = {
    # (a) genuine: this payment is seeded as received and unclaimed -> PAKKA
    "a_genuine_pakka": {"txn_id": "840217396001", "amount": 2500, "sender": "Sana Javed", "number": "03000000012",
                        "seed_minutes_ago": 3},
    # (c) the SAME reference as a seeded payment (PAKKA #2, Rs 750) but the amount was edited to Rs 7,500
    "c_edited_amount": {"txn_id": "840217395102", "amount": 7500, "sender": "Sana Javed", "number": "03000000012"},
    # (d) reference that is not in the database (yet): NOT_YET, later NOT_FOUND
    "d_not_yet": {"txn_id": "840217397002", "amount": 1500, "sender": "Hamza Qureshi", "number": "03000000062"},
}
# (b) is a byte-identical copy of (a): uploaded after (a) it is ALREADY_USED.  (e) is a non-payment promo screen.
