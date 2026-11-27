
import requests
import re

BASE = "https://shop.amul.com"

scripts = [
    "/user/info.js?_v=1795159253431",
    "/ms/store/amul/auto/EN/storeinfo.js?version=ms17613443_1795158279851",
    "/shop.amul.com/global/assets/mystore/js/mystore_vue-770fb3824cd.js",
    "/ms/store/amul/cacheEntities/auto/EN/storedata.js?version=ms17613443_1795156264365",
]

keywords = [
    "contact", "email", "phone", "support",
    "enquiry", "inquiry", "api"
]

for path in scripts:
    url = path if path.startswith("http") else BASE + path

    print("\n" + "=" * 65)
    print("FILE:", url)

    try:
        response = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=25
        )

        print("HTTP:", response.status_code)

        if response.status_code != 200:
            continue

        content = response.text
        lines = content.splitlines()

        found = 0

        for index, line in enumerate(lines):
            if any(word in line.lower() for word in keywords):
                print(f"\nLine {index + 1}:")
                print(line[:700])
                found += 1

                if found >= 8:
                    break

        if found == 0:
            print("No matching keywords found.")

    except requests.RequestException as error:
        print("Error:", type(error).__name__)
