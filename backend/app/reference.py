"""Reference lists shared by validation, the database seed and the desk."""

# Kenya's 47 counties with their official county codes.
COUNTIES: dict[int, str] = {
    1: "Mombasa", 2: "Kwale", 3: "Kilifi", 4: "Tana River", 5: "Lamu", 6: "Taita-Taveta",
    7: "Garissa", 8: "Wajir", 9: "Mandera", 10: "Marsabit", 11: "Isiolo", 12: "Meru",
    13: "Tharaka-Nithi", 14: "Embu", 15: "Kitui", 16: "Machakos", 17: "Makueni", 18: "Nyandarua",
    19: "Nyeri", 20: "Kirinyaga", 21: "Murang'a", 22: "Kiambu", 23: "Turkana", 24: "West Pokot",
    25: "Samburu", 26: "Trans Nzoia", 27: "Uasin Gishu", 28: "Elgeyo-Marakwet", 29: "Nandi",
    30: "Baringo", 31: "Laikipia", 32: "Nakuru", 33: "Narok", 34: "Kajiado", 35: "Kericho",
    36: "Bomet", 37: "Kakamega", 38: "Vihiga", 39: "Bungoma", 40: "Busia", 41: "Siaya",
    42: "Kisumu", 43: "Homa Bay", 44: "Migori", 45: "Kisii", 46: "Nyamira", 47: "Nairobi",
}
COUNTY_CODE_BY_NAME: dict[str, int] = {name: code for code, name in COUNTIES.items()}

KINDS = ("incident", "claim")
CATEGORIES = ("illness", "water", "deaths", "animals", "facility", "other")
STARTED = ("today", "days", "week")
CHANNELS = ("whatsapp", "facebook", "tiktok", "x", "radio", "community", "other")
LANGS = ("en", "sw")

# Desk workflow states for a report.
STATUSES = ("new", "verifying", "confirmed", "not_confirmed", "false_alarm", "sent_to_review", "rejected")

# Fact-checks
FACT_CHECK_STATUSES = ("draft", "in_review", "approved")
VERDICTS = ("false", "misleading", "context", "true", "unproven")
TOPICS = (
    "vaccines", "malaria", "cholera", "mpox", "maternal", "chronic", "antibiotics", "outbreak", "zoonotic",
    "other",
)
HARM_LEVELS = ("low", "medium", "high")
# Starting harm level by topic; the desk can change it. Shows how urgently a claim needs a verdict.
DEFAULT_HARM = {
    "vaccines": "high", "outbreak": "high", "chronic": "high",
    "antibiotics": "medium", "malaria": "medium", "cholera": "medium", "mpox": "medium", "maternal": "medium",
    "zoonotic": "low", "other": "low",
}
