"""
Delight Foods lead engine (delightfoods.com), run inside the Dhampur Green server.

Public persona landing pages live at /delight/ (no login, they pull traffic),
the team page at /delight-admin/ (behind the dashboard login). Data stays in
its own SQLite file (delight.db) so the two brands never mix.

    catalog.py   products from delightfoods.com (Shopify products.json), refreshed daily
    personas.py  the 11 buyer personas: who they are, the pitch, the products
    store.py     leads, visits, clicks, social posts (delight.db)
    site.py      public landing pages, enquiry form, tracked "Buy" links
    social.py    content calendar and auto-posting (Instagram, Facebook, Pinterest, LinkedIn)
    outreach.py  B2B leads (from the Dhampur engine and the forms), email / WhatsApp pitch
    admin.py     the team page and its API
"""
