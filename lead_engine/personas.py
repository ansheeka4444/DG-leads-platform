"""
The 17 consumer personas of the Dhampur Green Consumer Communication Kit
(December 2026), applied to the lead engine.

Our leads are businesses. Each one is filed under the consumer persona it
sells to or serves (the kit's "Reach via" column): a bakery reaches the Home
Baker, a cafe or hotel the Chai Loyalist, a kirana the Everyday Household,
an organic store the Clean-Label Purist, and so on. The persona decides the
pitch: the kit's headline, key message and hero products, plus its
signature point-of-sale piece offered to the business, and the persona's
banner image (assets/personas/NN_key.jpg, cut from the persona collage).

Every pitch follows the kit's compliance checklist (FSSAI Advertising and
Claims Regulations 2018): no health, remedy, immunity, digestion, energy or
low-GI claims, never "healthy" / "guilt-free" / "superfood" / "chemical-free",
nothing against white sugar or other brands, "organic" only for certified
SKUs, and "made without sulphur" is not claimed in cold outreach.

python -m lead_engine.personas [--dry-run]   file every lead under its persona
"""

import argparse
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

ASSET_DIR = Path(__file__).resolve().parent.parent / "assets" / "personas"

SIGN_OFF = """Together, We Grow.

Warm regards,
{sender_name}
Dhampur Green · Unrefined since 1933
Call / WhatsApp {company_phone} · {company_phone_2} · {company_email}"""

_GREETING = "Dear {greeting_name},\n\nGreetings from Dhampur Green, unrefined since 1933.\n\n"
_ASK = ("\n\nJust reply PRICE for our trade price list, or SAMPLE and we will send you a sample pack. "
        "Prefer WhatsApp? {company_phone}.\n\n")


def _email(hook, offer):
    return _GREETING + hook.strip() + "\n\nFor {business_name} we can offer:\n" + "\n".join(
        f"- {line}" for line in offer) + _ASK + SIGN_OFF


PERSONAS = {
    # ---------------------------------------------------- Health and wellness
    "sugar_swapper": {
        "num": 1, "label": "Sugar Swapper", "cluster": "Health and wellness", "priority": "Start here",
        "who": "Urban families, 28-45, metros, replacing refined sugar at home",
        "reach": "Supermarkets, modern trade, quick commerce; dairy, ice-cream and beverage makers",
        "headline": "Swap the sugar, not the recipe.",
        "key_message": "The easiest swap in the kitchen: unrefined jaggery that goes wherever sugar goes.",
        "hero_products": ["Organic Jaggery Powder (800 g)", "Jaggery Cubes – Gur ki Dali (650 g)", "Desi Khand"],
        "signature": "Shelf strip and banner: “Swap the sugar, not the recipe.”",
        "watch_outs": "Never say “healthier than sugar” or call white sugar harmful.",
        "email_subject": "Swap the sugar, not the recipe | Jaggery for {business_name}",
        "email_body": _email(
            "More families in {city} are moving from white sugar to jaggery at home, and they want a swap that "
            "works in everything they already make: chai, curd, smoothies, kulfi and halwa. Our Organic Jaggery "
            "Powder goes wherever sugar goes. It is unrefined, made from sugarcane juice.",
            ["Organic Jaggery Powder (800 g), Jaggery Cubes – Gur ki Dali (650 g) and Desi Khand",
             "Trade pricing, with bulk packs if you use it in your own recipes",
             "A ready shelf strip and banner for your store: “Swap the sugar, not the recipe.”"]),
        "whatsapp_body": "Namaste {greeting_name}! Dhampur Green here, unrefined since 1933. Cheeni ki jagah, gur ki shakkar: our Organic Jaggery Powder goes wherever sugar goes (chai, curd, desserts). Trade pricing + a free shelf strip for {business_name}. May we send samples? Call / WhatsApp {company_phone}",
    },
    "gym_regular": {
        "num": 2, "label": "Gym Regular", "cluster": "Health and wellness", "priority": "Later",
        "who": "20-35, fitness-focused", "reach": "Gyms, fitness studios, nutrition stores",
        "headline": "Old-school snack. New-school gym bag.",
        "key_message": "The pre-gym snack India grew up on, now in a pouch for your gym bag.",
        "hero_products": ["Gur Chana (150 g)", "Jaggery Cubes – Gur ki Dali (650 g)"],
        "signature": "Gym counter poster: “Gur chana: the pre-workout snack your grandfather already knew about.”",
        "watch_outs": "No stamina, performance or “energy boost” lines; protein claims only if the panel qualifies.",
        "email_subject": "Old-school snack. New-school gym bag. | Gur Chana for {business_name}",
        "email_body": _email(
            "Before protein shakes, there was gur chana. Our Gur Chana is roasted chana in a jaggery coat, in a "
            "150 g pouch that lives in a gym bag: an easy counter snack for your members.",
            ["Gur Chana (150 g) pouches and Jaggery Cubes – Gur ki Dali (650 g)",
             "Counter pricing and a display box",
             "A gym counter poster: “Gur chana: the pre-workout snack your grandfather already knew about.”"]),
        "whatsapp_body": "Namaste {greeting_name}! Dhampur Green here. Gym se pehle, gur chana: roasted chana in a jaggery coat, 150 g pouch for the gym bag. Counter pricing + display box + poster for {business_name}. Samples? Call / WhatsApp {company_phone}",
    },
    "ayurveda_follower": {
        "num": 3, "label": "Ayurveda Follower", "cluster": "Health and wellness", "priority": "Later",
        "who": "40+, tradition-minded", "reach": "Ayurveda stores, chemists, pansaris",
        "headline": "The winter ritual, now in a jar.",
        "key_message": "Your family's winter rituals, ready in a spoon: jaggery blended with ginger, haldi or black pepper.",
        "hero_products": ["Ginger, Turmeric and Black Pepper Jaggery Powders (300 g)", "Haldi Masala Gur for Doodh (250 g)"],
        "signature": "Shelf talker: “Ginger · Turmeric · Black Pepper. Jaggery powders for your winter rituals.”",
        "watch_outs": "No remedy, immunity, cold-and-cough, lung or detox claims; no Ayurvedic treatment language.",
        "email_subject": "The winter ritual, now in a jar | Flavoured jaggery for {business_name}",
        "email_body": _email(
            "Gur with adrak after dinner. Haldi gur in warm milk. Your customers already know these winter "
            "habits. Our flavoured jaggery powders keep them going, one spoon at a time, and winter is when "
            "they are asked for most.",
            ["Ginger, Turmeric and Black Pepper Jaggery Powders (300 g) and Haldi Masala Gur for Doodh (250 g)",
             "Retail packs at trade pricing",
             "A shelf talker: “Ginger · Turmeric · Black Pepper. Jaggery powders for your winter rituals.”"]),
        "whatsapp_body": "Namaste {greeting_name}! Dhampur Green here. Sardi ki purani reet, ek chammach mein: Ginger, Turmeric and Black Pepper Jaggery Powders and Haldi Masala Gur for Doodh. Trade pricing + shelf talker for {business_name}. Samples? Call / WhatsApp {company_phone}",
    },
    "mindful_parent": {
        "num": 4, "label": "Mindful Parent", "cluster": "Health and wellness", "priority": "Later",
        "who": "Parents of children aged 2-12", "reach": "Kids' stores, playschools, parenting platforms",
        "headline": "Ingredients: jaggery. That's the list.",
        "key_message": "Sweeten family favourites with a one-word ingredient list: jaggery.",
        "hero_products": ["Organic Jaggery Powder (800 g)", "Jaggery Sprinkles (200 g)", "Gur Oats Jaggery Cookies (200 g)"],
        "signature": "Recipe cards: “5 lunchbox treats with a spoon of gur” (for kids aged 2+).",
        "watch_outs": "Speak to parents, not children; ages 2+ only; no growth, brain or immunity claims.",
        "email_subject": "Ingredients: jaggery. That's the list. | Dhampur Green for {business_name}",
        "email_body": _email(
            "Parents read labels. Our jaggery powder has a one-word ingredient list: jaggery. Parents stir a "
            "little into milk or ragi porridge, or bake it into weekend cookies, for kids aged 2 and up.",
            ["Organic Jaggery Powder (800 g), Jaggery Sprinkles (200 g) and Gur Oats Jaggery Cookies (200 g)",
             "Trade pricing for your store",
             "Recipe cards for parents: “5 lunchbox treats with a spoon of gur”"]),
        "whatsapp_body": "Namaste {greeting_name}! Dhampur Green here. Ingredients: jaggery. That's the list. Organic Jaggery Powder, Jaggery Sprinkles and Gur Oats Cookies for parents (kids aged 2+). Trade pricing + recipe cards for {business_name}. Samples? Call / WhatsApp {company_phone}",
    },
    "new_mothers_family": {
        "num": 5, "label": "New Mother's Family", "cluster": "Health and wellness", "priority": "Later",
        "who": "Mothers, mothers-in-law", "reach": "Maternity and baby-care stores, maternity communities",
        "headline": "Panjeeri, made the way the recipe says.",
        "key_message": "The postpartum panjeeri tradition, made with organic jaggery, gond, dry fruits and desi ghee.",
        "hero_products": ["Gur Panjeeri (400 g)", "Organic Jaggery Powder (for homemade laddoos)"],
        "signature": "New-baby gift sleeve: “For the new mother, from all of us.”",
        "watch_outs": "No lactation, recovery, iron or haemoglobin claims; a traditional sweet, not a supplement.",
        "email_subject": "Panjeeri, made the way the recipe says | Dhampur Green",
        "email_body": _email(
            "Some recipes get passed down, not written down. Our Gur Panjeeri follows one: organic jaggery, "
            "edible gum, almonds, cashews, pistachios and desi ghee, in a 400 g box. It is the traditional sweet "
            "families look for when a new baby arrives.",
            ["Gur Panjeeri (400 g) and Organic Jaggery Powder for homemade laddoos",
             "Trade pricing for your store",
             "A new-baby gift sleeve: “For the new mother, from all of us.”"]),
        "whatsapp_body": "Namaste {greeting_name}! Dhampur Green here. Desi ghee, gond aur gur wali panjeeri, ready in a 400 g box. Trade pricing + new-baby gift sleeves for {business_name}. Samples? Call / WhatsApp {company_phone}",
    },
    "heritage_senior": {
        "num": 6, "label": "Heritage Senior", "cluster": "Health and wellness", "priority": "Later",
        "who": "60+", "reach": "Senior living, old-age homes",
        "headline": "After every meal, a little gur.",
        "key_message": "The after-meal gur habit, in ready-to-eat pieces with no blocks to break.",
        "hero_products": ["Gur Saunf (250 g)", "Jaggery Cubes – Gur ki Dali (650 g)"],
        "signature": "Large-print dining-table card: “Khaane ke baad, thoda sa gur.”",
        "watch_outs": "Taste and habit only: no digestion, blood-pressure or blood-sugar lines; 14 pt type or larger.",
        "email_subject": "After every meal, a little gur | Dhampur Green for {business_name}",
        "email_body": _email(
            "In most Indian homes, a meal wasn't over until someone passed the gur. Gur Saunf and Jaggery Cubes "
            "keep that habit going for your residents: neat, ready-to-eat pieces, with no blocks to break.",
            ["Gur Saunf (250 g) and Jaggery Cubes – Gur ki Dali (650 g)",
             "Dining-hall packs and regular supply",
             "Large-print dining-table cards: “Khaane ke baad, thoda sa gur.”"]),
        "whatsapp_body": "Namaste {greeting_name}! Dhampur Green here. Khaane ke baad, thoda sa gur: Gur Saunf and Jaggery Cubes, ready to eat, no blocks to break. Dining-hall packs for {business_name}. Samples? Call / WhatsApp {company_phone}",
    },
    # ------------------------------------------------------ Taste and cooking
    "everyday_household": {
        "num": 7, "label": "Everyday Household", "cluster": "Taste and cooking", "priority": "Caution",
        "who": "Tier 2/3 and regional cooks", "reach": "Kirana, general trade, wholesalers, regional chains",
        "headline": "Everyday gur, the same every time.",
        "key_message": "Everyday gur for dal, sambar and puran poli, in pack sizes that suit the household.",
        "hero_products": ["Pure Jaggery, vacuum-packed (1 kg)", "Jaggery blocks (220 g)", "Desi Khand (1 kg)"],
        "signature": "Kirana dangler and shelf wobbler in the local language: “Gur · 220 g | 1 kg vacuum pack · [MRP]”",
        "watch_outs": "Buys on price: lead with pack size, MRP and margin.",
        "email_subject": "Gur in 220 g and 1 kg packs, with trade margin | Dhampur Green",
        "email_body": _email(
            "Dal, sambar, puran poli, chikki: the everyday kitchen runs on gur. Dhampur Green gur comes in 220 g "
            "blocks and a vacuum-packed 1 kg pouch, the same every time, at a price that works for your counter.",
            ["Jaggery blocks (220 g), Pure Jaggery vacuum-packed (1 kg) and Desi Khand (1 kg)",
             "Trade margin on MRP, and distributor rates for wholesale",
             "A dangler and shelf wobbler in your local language"]),
        "whatsapp_body": "Namaste {greeting_name}! Dhampur Green Gur ab aapki dukaan ke liye: 220 g aur 1 kg vacuum pack mein, har baar ek jaisa. Trade margin aur MRP list ke liye reply karein ya call karein {company_phone}",
    },
    "home_baker": {
        "num": 8, "label": "Home Baker", "cluster": "Taste and cooking", "priority": "Start here",
        "who": "Hobby and micro-business bakers", "reach": "Bakeries, cake shops, baking-supply stores",
        "headline": "Caramel notes, straight from the cane.",
        "key_message": "A cane sweetener for every bake: jaggery powder, muscovado and desi khand for deep caramel flavour.",
        "hero_products": ["Organic Jaggery Powder", "Muscovado Sugar (500 g)", "Desi Khand", "Jaggery Syrup"],
        "signature": "A5 leaflet “Gur Bakes 101”, with the tip: “Start with half, then adjust to taste.”",
        "watch_outs": "Never call bakes “healthy” or “guilt-free”; test every recipe in-house.",
        "email_subject": "Caramel notes, straight from the cane | Jaggery for {business_name}",
        "email_body": _email(
            "Swap half the sugar in a banana bread for jaggery powder and the crumb turns darker and more "
            "toffee-like. Gur cakes, cookies and nan-khatai give your counter something different, and our cane "
            "sweeteners are made for exactly that.",
            ["Organic Jaggery Powder, Muscovado Sugar (500 g), Desi Khand and Jaggery Syrup",
             "Bulk packs and trade pricing for bakeries in {city}",
             "Our “Gur Bakes 101” recipe leaflet. Tip: replacing sugar with jaggery powder? Start with half, then adjust to taste."]),
        "whatsapp_body": "Namaste {greeting_name}! Dhampur Green here. Bake it with gur: Jaggery Powder, Muscovado and Desi Khand for deep caramel notes in cakes, cookies and nan-khatai. Bulk packs + trade pricing for {business_name}. Samples for a trial bake? Call / WhatsApp {company_phone}",
    },
    "chai_loyalist": {
        "num": 9, "label": "Chai Loyalist", "cluster": "Taste and cooking", "priority": "Start here",
        "who": "Daily tea and coffee drinkers", "reach": "Cafes, tea stalls, restaurants, hotels",
        "headline": "Gur wali chai, every morning.",
        "key_message": "Gur wali chai without breaking a block: cubes and chai-masala gur made for the cup.",
        "hero_products": ["Jaggery Cubes – Gur ki Dali (650 g)", "Gur Masala for Chai (250 g)", "Organic Jaggery Powder"],
        "signature": "Table tent and menu line: “Ask for it with gur. Our chai is sweetened with Dhampur Green jaggery.”",
        "watch_outs": "Keep winter campaigns about taste; no “immunity chai” or kadha framing.",
        "email_subject": "Gur wali chai on your menu | Dhampur Green for {business_name}",
        "email_body": _email(
            "Gur wali chai is a cup many of your guests grew up with. Our Jaggery Cubes – Gur ki Dali make it "
            "simple: one cube, one cup, no block-breaking. Gur Masala for Chai adds jaggery and chai spices in "
            "one spoon. Kitchen tip: add the jaggery after the chai comes off the flame so the milk doesn't split.",
            ["Jaggery Cubes – Gur ki Dali (650 g), Gur Masala for Chai (250 g) and Organic Jaggery Powder for desserts",
             "Kitchen packs at trade pricing",
             "Table tents and a menu line: “Ask for it with gur. Our chai is sweetened with Dhampur Green jaggery.”"]),
        "whatsapp_body": "Namaste {greeting_name}! Dhampur Green here. Gur wali chai, roz subah: Jaggery Cubes (one cube, one cup) and Gur Masala for Chai. Kitchen packs + free table tents “Ask for it with gur” for {business_name}. Samples? Call / WhatsApp {company_phone}",
    },
    "gourmet_explorer": {
        "num": 10, "label": "Gourmet Explorer", "cluster": "Taste and cooking", "priority": "Later",
        "who": "Premium, experimental foodies", "reach": "Gourmet stores, delis, curated boxes",
        "headline": "Not all gur tastes the same.",
        "key_message": "Cane, palm and coconut: three sweeteners with three distinct flavours, from one house.",
        "hero_products": ["Palm Jaggery Powder", "Palm Mishri (350 g)", "Coconut Jaggery Powder (250 g)", "Muscovado"],
        "signature": "Tasting card and sampler box: cane, palm and coconut side by side.",
        "watch_outs": "No “low glycemic index” for palm or coconut products.",
        "email_subject": "Not all gur tastes the same | Cane, palm and coconut sweeteners",
        "email_body": _email(
            "Palmyra sap from South India's coast. Coconut flower nectar. Sugarcane. Three sweeteners with three "
            "distinct flavours, from one house: a range curious food lovers like to taste side by side.",
            ["Palm Jaggery Powder, Palm Mishri (350 g), Coconut Jaggery Powder (250 g) and Muscovado",
             "Trade pricing for gourmet shelves and curated boxes",
             "Tasting cards and a sampler box for your store"]),
        "whatsapp_body": "Namaste {greeting_name}! Dhampur Green here. Not all gur tastes the same: Palm Jaggery Powder, Palm Mishri, Coconut Jaggery Powder and Muscovado. Trade pricing + tasting cards for {business_name}. Samples? Call / WhatsApp {company_phone}",
    },
    # --------------------------------------------------- Values and lifestyle
    "clean_label_purist": {
        "num": 11, "label": "Clean-Label Purist", "cluster": "Values and lifestyle", "priority": "Later",
        "who": "Label readers, organic shoppers", "reach": "Organic and health-food stores, clean-label food makers",
        "headline": "Read the label. That's the point.",
        "key_message": "Know exactly what's in the jar: certified organic jaggery, with the certificate one tap away.",
        "hero_products": ["Organic Jaggery Powder", "Organic Desi Khand", "Organic Brown Sugar"],
        "signature": "QR proof card: “Scan for our organic certificate and latest test report.”",
        "watch_outs": "“Organic” only on certified SKUs (Jaivik Bharat); “no chemical clarificants”, never “chemical-free”.",
        "email_subject": "Read the label. That's the point. | Certified organic jaggery",
        "email_body": _email(
            "Your shoppers read labels, and so do we. Our Organic Jaggery Powder, Organic Desi Khand and Organic "
            "Brown Sugar are certified organic, with a short, plain ingredient list for your shelves or your own "
            "recipes. The organic certificate and our latest test report come with every quote.",
            ["Organic Jaggery Powder, Organic Desi Khand and Organic Brown Sugar",
             "Retail packs and bulk packs for manufacturers",
             "A QR proof card for your shelf: “Scan for our organic certificate and latest test report.”"]),
        "whatsapp_body": "Namaste {greeting_name}! Dhampur Green here. Read the label. That's the point: certified organic Jaggery Powder, Desi Khand and Brown Sugar, certificate shared with every quote. Trade pricing + QR proof card for {business_name}. Samples? Call / WhatsApp {company_phone}",
    },
    "plant_based_eater": {
        "num": 12, "label": "Plant-Based Eater", "cluster": "Values and lifestyle", "priority": "Later",
        "who": "Vegans, flexitarians", "reach": "Vegan cafes and stores",
        "headline": "Pour it where the honey used to go.",
        "key_message": "A plant-based pour for pancakes, granola and dressings: jaggery syrup where you'd use honey.",
        "hero_products": ["Jaggery Syrup", "Organic Jaggery Powder", "Coconut Jaggery Powder"],
        "signature": "15-second reel: honey jar out, jaggery syrup in. “Made from sugarcane. Nothing from bees.”",
        "watch_outs": "Say “honey alternative”, never “vegan honey”; no vegan logo before FSSAI vegan registration.",
        "email_subject": "Pour it where the honey used to go | Jaggery syrup for {business_name}",
        "email_body": _email(
            "Pancakes, granola, dressings, oat-milk lattes: our jaggery syrup pours where honey used to. Made "
            "from sugarcane, nothing from bees: an easy honey alternative for your menu and shelves.",
            ["Jaggery Syrup, Organic Jaggery Powder and Coconut Jaggery Powder",
             "Kitchen and retail packs at trade pricing",
             "A 15-second reel for your page: “Made from sugarcane. Nothing from bees.”"]),
        "whatsapp_body": "Namaste {greeting_name}! Dhampur Green here. Pour it where the honey used to go: jaggery syrup, made from sugarcane, nothing from bees. Trade pricing for {business_name}. Samples? Call / WhatsApp {company_phone}",
    },
    "gen_z_snacker": {
        "num": 13, "label": "Gen Z Snacker", "cluster": "Values and lifestyle", "priority": "Later",
        "who": "18-25, students, young professionals", "reach": "College canteens, campus stores, hostels",
        "headline": "Your nani's snack, now bag-sized.",
        "key_message": "Gur, but make it a snack: crunchy, shareable and bag-sized.",
        "hero_products": ["Gur Chana (150 g)", "Gur Oats Jaggery Cookies (200 g)", "Gur Pista Nan-Khatai (200 g)"],
        "signature": "Campus sampling card: “Gur chana or gur cookies? Vote at [handle].”",
        "watch_outs": "18+ only; no “healthy snack” or “guilt-free”; influencer posts carry an ASCI label.",
        "email_subject": "Your nani's snack, now bag-sized | Gur snacks for {business_name}",
        "email_body": _email(
            "The snack your students' nanis hid in the steel dabba, now in a pouch that fits a college bag. Gur "
            "Chana, Gur Oats Jaggery Cookies and Gur Pista Nan-Khatai are crunchy, shareable counter snacks.",
            ["Gur Chana (150 g), Gur Oats Jaggery Cookies (200 g) and Gur Pista Nan-Khatai (200 g)",
             "Counter pricing and a display box",
             "Campus sampling cards: “Gur chana or gur cookies? Vote.”"]),
        "whatsapp_body": "Namaste {greeting_name}! Dhampur Green here. Your nani's snack, now bag-sized: Gur Chana, Gur Oats Cookies and Gur Pista Nan-Khatai for your counter. Pricing + display box for {business_name}. Samples? Call / WhatsApp {company_phone}",
    },
    # ------------------------------------------------------------- Occasions
    "festival_keeper": {
        "num": 14, "label": "Festival Keeper", "cluster": "Occasions", "priority": "Start here",
        "who": "Households observing Sankranti, Lohri, Pongal, Bihu and vrats",
        "reach": "Sweet shops, confectioners, caterers, puja and prasad stores",
        "headline": "Every festival starts with a little gur.",
        "key_message": "Every festival that needs gur, covered: til-gur for Sankranti, revdi for Lohri, sakkarai pongal, Bihu pitha and prasad.",
        "hero_products": ["Jaggery Cubes – Gur ki Dali (650 g)", "Pure Jaggery (1 kg)", "Organic Jaggery Powder",
                          "Gur Panjeeri (400 g)", "Gur Til Cookies"],
        "signature": "Festival endcap header: “Festival Gur Store: Sankranti · Lohri · Pongal · Bihu.”",
        "watch_outs": "Native-speaker check on regional lines; no deity images on throwaway pieces.",
        "email_subject": "Every festival starts with a little gur | Plan your Sankranti stock",
        "email_body": _email(
            "Til-gur for Sankranti, revdi and gajak for Lohri, sakkarai pongal, Bihu pitha and prasad for every "
            "puja: January runs on gur, and the rush starts about three weeks before. Let's plan your festive gur "
            "for {business_name} now, so your karigars never run short.",
            ["Jaggery Cubes – Gur ki Dali (650 g), Pure Jaggery (1 kg), Organic Jaggery Powder, Gur Panjeeri and Gur Til Cookies",
             "Bulk packs for production, with festive-season supply planning",
             "A festival counter header: “Festival Gur Store: Sankranti · Lohri · Pongal · Bihu.”"]),
        "whatsapp_body": "Namaste {greeting_name}! Dhampur Green here. Every festival starts with a little gur: Sankranti, Lohri, Pongal aur Bihu ke liye gur ka stock abhi plan karein. Bulk packs + festival counter header for {business_name}. Samples? Call / WhatsApp {company_phone}",
    },
    "healthy_gifter": {
        # "Healthy Gifter" is an internal label only: customer copy never says "healthy".
        "num": 15, "label": "Healthy Gifter", "cluster": "Occasions", "priority": "Start here",
        "who": "People replacing mithai as gifts", "reach": "Gift shops, hamper makers, dry-fruit stores, corporate gifting",
        "headline": "Give something with a story.",
        "key_message": "A gift with a story: jaggery treats and hampers from a house making sweeteners since 1933.",
        "hero_products": ["Gift hampers", "Gur Pista Nan-Khatai (200 g)", "Gur Panjeeri (400 g)", "Jaggery Cubes jar", "Palm Mishri"],
        "signature": "Hamper insert card with a blank panel for a personal message.",
        "watch_outs": "Never call hampers “healthy” or “guilt-free” in customer-facing copy.",
        "email_subject": "Give something with a story | Jaggery gift hampers for {business_name}",
        "email_body": _email(
            "This festive season your customers are looking for something other than the fifth mithai box. Our "
            "hampers bring together Gur Pista Nan-Khatai, Gur Panjeeri and jaggery cubes, from a house making "
            "sweeteners since 1933.",
            ["Ready gift hampers, or Gur Pista Nan-Khatai, Gur Panjeeri, Jaggery Cubes jars and Palm Mishri for your own boxes",
             "Bulk and corporate-gifting pricing, shipped across India",
             "Hamper insert cards with a blank panel for a personal message"]),
        "whatsapp_body": "Namaste {greeting_name}! Dhampur Green here. Mithai ki jagah, gur ki saugaat: jaggery gift hampers with Gur Pista Nan-Khatai, Gur Panjeeri and jaggery cubes. Bulk / corporate pricing for {business_name}. Tell us how many you need: {company_phone}",
    },
    # -------------------------------------------------------------- Overseas
    "nri_home_cook": {
        "num": 16, "label": "NRI Home Cook", "cluster": "Overseas", "priority": "Start here",
        "who": "Diaspora in the US, UK, Canada, Gulf and Australia", "reach": "Indian grocers abroad, Amazon US",
        "headline": "Home tastes like gur.",
        "key_message": "The jaggery your customers' family recipes were written for.",
        "hero_products": ["Jaggery Cubes – Gur ki Dali (650 g)", "Jaggery Powder", "Gur Masala for Chai", "Gur Chana"],
        "signature": "Shelf banner: “Indian jaggery, the way your recipes need it. Since 1933.”",
        "watch_outs": "Abroad: no health claims (FDA); “organic” only with the market's certification.",
        "email_subject": "Home tastes like gur | Dhampur Green jaggery for {business_name}",
        "email_body": _email(
            "Your customers' family recipes say “add gur”, and they don't want to swap in brown sugar. Dhampur "
            "Green jaggery is already on Amazon US, and we supply Indian grocery stores directly too.",
            ["Jaggery Cubes – Gur ki Dali (650 g), Jaggery Powder, Gur Masala for Chai and Gur Chana",
             "Export pricing and shipping to your market",
             "A shelf banner: “Indian jaggery, the way your recipes need it. Since 1933.”"]),
        "whatsapp_body": "Hello {greeting_name}! Dhampur Green here, unrefined since 1933. Home tastes like gur: Jaggery Cubes, Jaggery Powder, Gur Masala for Chai and Gur Chana for your store. Export pricing for {business_name}? WhatsApp {company_phone}",
    },
    "global_sweetener_shopper": {
        "num": 17, "label": "Global Natural-Sweetener Shopper", "cluster": "Overseas", "priority": "Caution",
        "who": "Western health-food buyers", "reach": "Natural-food stores abroad",
        "headline": "Meet jaggery: whole cane sugar, unrefined.",
        "key_message": "Unrefined whole cane sugar from India, for coffee, oats and baking.",
        "hero_products": ["Jaggery Powder", "Jaggery Cubes – Gur ki Dali (650 g)", "Coconut Jaggery Powder", "Muscovado"],
        "signature": "Explainer card: “Cane → juice → slow-cooked → jaggery. No refining step.”",
        "watch_outs": "Unfamiliar word: budget for sampling; compete with panela and coconut sugar on taste, not health.",
        "email_subject": "Meet jaggery: whole cane sugar, unrefined | Dhampur Green",
        "email_body": _email(
            "Jaggery (say JAG-uh-ree) is sugarcane juice cooked down until it sets: unrefined, with deep caramel "
            "notes. Your shoppers can use it in coffee, oatmeal and baking, like other whole cane sugars.",
            ["Jaggery Powder, Jaggery Cubes, Coconut Jaggery Powder and Muscovado",
             "Samples for an in-store tasting, and export pricing",
             "An explainer card: “Cane → juice → slow-cooked → jaggery. No refining step.”"]),
        "whatsapp_body": "Hello {greeting_name}! Dhampur Green here. Meet jaggery: whole cane sugar, unrefined, with deep caramel notes for coffee, oats and baking. Samples for an in-store tasting at {business_name}? WhatsApp {company_phone}",
    },
}

for _key, _meta in PERSONAS.items():
    _meta["image"] = ASSET_DIR / f"{_meta['num']:02d}_{_key}.jpg"

PRIORITY_ORDER = {"Start here": 0, "Later": 1, "Caution": 2}

# ---------------------------------------------------------------- classify

def _rx(words):
    return re.compile(r"(?<![a-z])(" + "|".join(sorted(map(re.escape, words), key=len, reverse=True)) + r")(?![a-z])")


# Name / enquiry words, checked first, in this order (most specific first).
_NAME_RULES = [
    ("gym_regular", _rx(["gym", "gyms", "fitness", "crossfit", "workout", "protein", "supplements", "nutrition store"])),
    ("ayurveda_follower", _rx(["ayurved", "ayurveda", "ayurvedic", "herbal", "panchkarma", "chemist", "pharmacy"])),
    ("new_mothers_family", _rx(["maternity", "mother care", "mothercare", "postnatal", "panjiri", "panjeeri"])),
    ("mindful_parent", _rx(["kids", "kid's", "baby store", "baby shop", "baby stores", "baby care", "babies", "toddler", "playschool", "play school", "preschool", "montessori", "creche", "firstcry"])),
    ("heritage_senior", _rx(["old age", "oldage", "senior living", "senior citizen", "elder care", "vridh", "vridha", "vriddha", "retirement"])),
    ("gen_z_snacker", _rx(["college", "campus", "university", "students", "student"])),
    ("plant_based_eater", _rx(["vegan", "plant based", "plant-based"])),
    ("clean_label_purist", _rx(["organic", "organics", "millet", "millets", "natural foods", "health food", "health foods", "farm fresh"])),
    ("gourmet_explorer", _rx(["gourmet", "deli", "delicatessen", "artisan", "artisanal", "fine foods", "foodhall", "epicure", "nature's basket", "natures basket"])),
    ("healthy_gifter", _rx(["gift", "gifts", "gifting", "hamper", "hampers", "dry fruit", "dry fruits", "dryfruit", "dryfruits", "meva", "mewa", "mewe"])),
    ("festival_keeper", _rx(["gajak", "chikki", "revdi", "rewari", "rewri", "tilkut", "til", "puja", "pooja", "samagri", "prasad", "mandir", "temple"])),
    ("chai_loyalist", _rx(["chai", "chaay", "chaayos", "tea", "tapri", "kettle", "coffee", "cafe", "café", "kafe"])),
    ("home_baker", _rx(["bake", "bakes", "baker", "bakers", "bakery", "bakehouse", "cake", "cakes", "patisserie", "pastry", "baking"])),
    ("everyday_household", _rx(["kirana", "provision", "provisions", "general store", "general stores", "kiryana"])),
]

_WEAK = {"festival_keeper", "chai_loyalist", "home_baker", "everyday_household"}

_CATEGORY = {
    **dict.fromkeys(("bakery", "pastry", "bakery_industry"), "home_baker"),
    **dict.fromkeys(("tea", "coffee", "cafe", "restaurant", "fast_food", "food_court", "hotel", "guest_house",
                     "motel", "resort", "hostel", "bar", "pub", "biergarten"), "chai_loyalist"),
    **dict.fromkeys(("confectionery", "chocolate", "caterer"), "festival_keeper"),
    **dict.fromkeys(("supermarket", "department_store", "mall", "dairy", "ice_cream", "beverages",
                     "milk_collection", "frozen_food"), "sugar_swapper"),
    **dict.fromkeys(("convenience", "general", "variety_store", "wholesale", "distributor", "spices", "food",
                     "marketplace", "greengrocer", "kiosk"), "everyday_household"),
    **dict.fromkeys(("organic", "health_food"), "clean_label_purist"),
    # OSM "deli" in India is mostly a provision store; gourmet delis are found by name.
    "deli": "everyday_household",
    "gift": "healthy_gifter",
    "fitness_centre": "gym_regular", "sports_centre": "gym_regular",
    "chemist": "ayurveda_follower", "herbalist": "ayurveda_follower", "pharmacy": "ayurveda_follower",
    "baby_goods": "mindful_parent", "kindergarten": "mindful_parent",
    "social_facility": "heritage_senior",
    "college": "gen_z_snacker", "university": "gen_z_snacker",
}

_INDIAN_GROCER = _rx(["indian", "desi", "india", "patel brothers", "apna bazar", "bazaar", "masala"])


def _is_abroad(city):
    text = (city or "").strip().lower()
    return bool(text) and "india" not in text and "," in text


@lru_cache(maxsize=262144)
def classify_persona(category, business_name="", city="", enquiry=""):
    """The consumer persona a business sells to -> persona key."""
    name = (business_name or "").lower()
    cat = str(category or "").strip().lower().replace(" ", "_")
    words = f"{name} {(enquiry or '').lower()}"
    if _is_abroad(city):
        return "nri_home_cook" if _INDIAN_GROCER.search(name) else "global_sweetener_shopper"
    category_key = _CATEGORY.get(cat)
    generic = category_key in (None, "everyday_household", "sugar_swapper")
    for key, pattern in _NAME_RULES:
        # Specific words (gym, organic, gift, college...) always decide. Common
        # ones (tea, cake, temple...) only refine a generic shop: "Hotel Temple
        # View" stays a hotel, "Raj General Store Bakery" becomes a baker.
        if pattern.search(words) and (key not in _WEAK or generic):
            return key
    if cat in _CATEGORY:
        return _CATEGORY[cat]
    if cat.endswith("_industry"):
        return "clean_label_purist"  # food makers: clean ingredient lists
    return "sugar_swapper"  # website enquirers and anyone else: the easiest swap


def _enquiry(lead):
    notes = lead.get("notes") or ""
    return notes[:400] if lead.get("source_name") == "Website" or lead.get("category") == "inbound_enquiry" else ""


def persona_for(lead):
    return lead.get("persona") or classify_persona(
        lead.get("category"), lead.get("business_name"), lead.get("city"), _enquiry(lead))


def persona_label(key):
    meta = PERSONAS.get(key)
    return meta["label"] if meta else ""


def persona_list():
    return [
        {"key": key, "num": m["num"], "label": m["label"], "cluster": m["cluster"], "priority": m["priority"],
         "who": m["who"], "reach": m["reach"], "headline": m["headline"], "key_message": m["key_message"],
         "hero_products": m["hero_products"], "signature": m["signature"], "watch_outs": m["watch_outs"]}
        for key, m in PERSONAS.items()
    ]


def update_all(dry_run=False):
    """File every lead under its persona; writes only what changed."""
    from .storage import get_connection, init_storage

    init_storage()
    with get_connection() as con:
        rows = con.execute("SELECT id, category, business_name, city, notes, source_name, persona, "
                           "COALESCE(archived, 0) AS archived FROM contact_recovery").fetchall()
        counts, changes = Counter(), []
        for row in rows:
            lead = dict(row)
            key = classify_persona(lead["category"], lead["business_name"], lead["city"], _enquiry(lead))
            if not row["archived"]:
                counts[key] += 1
            if key != row["persona"]:
                changes.append((key, row["id"]))
        if changes and not dry_run:
            con.executemany("UPDATE contact_recovery SET persona = ? WHERE id = ?", changes)
            con.commit()
    order = sorted(counts.items(), key=lambda kv: PERSONAS[kv[0]]["num"])
    return {"personas": {PERSONAS[k]["label"]: n for k, n in order}, "changed": len(changes)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="File every lead under its consumer persona")
    parser.add_argument("--dry-run", action="store_true")
    print(update_all(dry_run=parser.parse_args().dry_run))
