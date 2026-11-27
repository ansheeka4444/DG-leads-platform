
"""
India-wide location planner for Dhampur Green Lead Engine.

This is a starter city-level coverage list, not an exhaustive list of
all Indian cities or districts. The list can be expanded over time.
"""

from typing import Iterable


COUNTRY = "India"

# State / UT -> starter city list
INDIA_LOCATIONS = {
    "Andhra Pradesh": [
        "Visakhapatnam", "Vijayawada", "Guntur", "Tirupati",
        "Nellore", "Kurnool", "Rajahmundry", "Kakinada",
    ],
    "Arunachal Pradesh": [
        "Itanagar", "Naharlagun", "Pasighat", "Tawang",
    ],
    "Assam": [
        "Guwahati", "Dibrugarh", "Silchar", "Jorhat",
        "Tezpur", "Tinsukia",
    ],
    "Bihar": [
        "Patna", "Gaya", "Muzaffarpur", "Bhagalpur",
        "Darbhanga", "Purnia", "Bihar Sharif",
    ],
    "Chhattisgarh": [
        "Raipur", "Bhilai", "Bilaspur", "Korba", "Durg",
        "Rajnandgaon",
    ],
    "Goa": [
        "Panaji", "Margao", "Vasco da Gama", "Mapusa",
    ],
    "Gujarat": [
        "Ahmedabad", "Surat", "Vadodara", "Rajkot", "Bhavnagar",
        "Jamnagar", "Junagadh", "Anand", "Gandhinagar", "Morbi",
        "Vapi", "Mehsana",
    ],
    "Haryana": [
        "Gurugram", "Faridabad", "Panipat", "Ambala", "Hisar",
        "Karnal", "Rohtak", "Sonipat", "Yamunanagar",
    ],
    "Himachal Pradesh": [
        "Shimla", "Dharamshala", "Solan", "Mandi", "Kullu",
        "Baddi", "Una",
    ],
    "Jharkhand": [
        "Ranchi", "Jamshedpur", "Dhanbad", "Bokaro", "Hazaribagh",
        "Deoghar",
    ],
    "Karnataka": [
        "Bengaluru", "Mysuru", "Mangaluru", "Hubballi", "Belagavi",
        "Kalaburagi", "Davangere", "Shivamogga", "Udupi", "Tumakuru",
    ],
    "Kerala": [
        "Kochi", "Thiruvananthapuram", "Kozhikode", "Thrissur",
        "Kollam", "Kannur", "Alappuzha", "Palakkad", "Kottayam",
    ],
    "Madhya Pradesh": [
        "Indore", "Bhopal", "Jabalpur", "Gwalior", "Ujjain",
        "Sagar", "Dewas", "Satna", "Rewa",
    ],
    "Maharashtra": [
        "Mumbai", "Pune", "Nagpur", "Nashik", "Thane",
        "Chhatrapati Sambhajinagar", "Kolhapur", "Solapur",
        "Amravati", "Navi Mumbai", "Jalgaon", "Latur",
    ],
    "Manipur": [
        "Imphal", "Thoubal", "Churachandpur",
    ],
    "Meghalaya": [
        "Shillong", "Tura", "Jowai",
    ],
    "Mizoram": [
        "Aizawl", "Lunglei", "Champhai",
    ],
    "Nagaland": [
        "Kohima", "Dimapur", "Mokokchung",
    ],
    "Odisha": [
        "Bhubaneswar", "Cuttack", "Rourkela", "Sambalpur",
        "Berhampur", "Balasore", "Puri",
    ],
    "Punjab": [
        "Ludhiana", "Amritsar", "Jalandhar", "Patiala",
        "Bathinda", "Mohali", "Pathankot", "Hoshiarpur",
    ],
    "Rajasthan": [
        "Jaipur", "Jodhpur", "Udaipur", "Kota", "Ajmer",
        "Bikaner", "Alwar", "Bhilwara", "Sikar", "Sri Ganganagar",
    ],
    "Sikkim": [
        "Gangtok", "Namchi", "Geyzing",
    ],
    "Tamil Nadu": [
        "Chennai", "Coimbatore", "Madurai", "Tiruchirappalli",
        "Salem", "Tiruppur", "Erode", "Vellore", "Tirunelveli",
        "Thoothukudi", "Dindigul", "Thanjavur",
    ],
    "Telangana": [
        "Hyderabad", "Warangal", "Karimnagar", "Nizamabad",
        "Khammam", "Ramagundam", "Mahbubnagar",
    ],
    "Tripura": [
        "Agartala", "Udaipur", "Dharmanagar",
    ],
    "Uttar Pradesh": [
        "Lucknow", "Kanpur", "Ghaziabad", "Noida", "Agra",
        "Varanasi", "Meerut", "Prayagraj", "Bareilly", "Aligarh",
        "Moradabad", "Gorakhpur", "Jhansi", "Mathura", "Saharanpur",
        "Muzaffarnagar", "Rampur", "Firozabad", "Shahjahanpur",
        "Ayodhya", "Dhampur", "Bulandshahr", "Etawah", "Bijnor",
    ],
    "Uttarakhand": [
        "Dehradun", "Haridwar", "Roorkee", "Haldwani",
        "Rudrapur", "Kashipur", "Rishikesh", "Ramnagar",
    ],
    "West Bengal": [
        "Kolkata", "Howrah", "Durgapur", "Asansol", "Siliguri",
        "Bardhaman", "Kharagpur", "Malda",
    ],

    # Union Territories
    "Andaman and Nicobar Islands": [
        "Port Blair",
    ],
    "Chandigarh": [
        "Chandigarh",
    ],
    "Dadra and Nagar Haveli and Daman and Diu": [
        "Daman", "Diu", "Silvassa",
    ],
    "Delhi": [
        "New Delhi", "Delhi",
    ],
    "Jammu and Kashmir": [
        "Srinagar", "Jammu", "Anantnag", "Baramulla",
    ],
    "Ladakh": [
        "Leh", "Kargil",
    ],
    "Lakshadweep": [
        "Kavaratti",
    ],
    "Puducherry": [
        "Puducherry", "Karaikal",
    ],
}


def normalize_location(value: str) -> str:
    """Normalize a location string for matching."""
    return " ".join(value.strip().lower().split())


def get_states() -> list[str]:
    """Return all state and UT names."""
    return sorted(INDIA_LOCATIONS.keys())


def get_locations(state: str | None = None) -> list[dict]:
    """
    Return locations as structured records.

    If state is supplied, return only locations belonging to that state/UT.
    """
    result = []

    for state_name, cities in INDIA_LOCATIONS.items():
        if state and normalize_location(state_name) != normalize_location(state):
            continue

        for city in cities:
            result.append({
                "city": city,
                "state": state_name,
                "country": COUNTRY,
                "query_location": f"{city}, {state_name}, India",
            })

    return result


def get_state_locations(state: str) -> list[dict]:
    """Shortcut to fetch locations from one state or UT."""
    return get_locations(state=state)


def get_location_batches(
    batch_size: int = 10,
    state: str | None = None,
) -> list[list[dict]]:
    """Split locations into batches for controlled discovery runs."""
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1")

    locations = get_locations(state=state)

    return [
        locations[i:i + batch_size]
        for i in range(0, len(locations), batch_size)
    ]


def iter_location_batches(
    batch_size: int = 10,
    state: str | None = None,
) -> Iterable[list[dict]]:
    """Yield location batches one at a time."""
    yield from get_location_batches(batch_size=batch_size, state=state)


def get_location_count(state: str | None = None) -> int:
    """Return total number of locations in the planner."""
    return len(get_locations(state=state))


if __name__ == "__main__":
    print("===== INDIA LOCATION PLANNER =====")
    print("States / UTs:", len(get_states()))
    print("Locations:", get_location_count())
    print("Batch size: 10")
    print("Total batches:", len(get_location_batches(batch_size=10)))

    print("\n===== FIRST 10 LOCATIONS =====")
    for location in get_locations()[:10]:
        print(location["query_location"])

    print("\n===== SAMPLE BATCH =====")
    for location in get_location_batches(batch_size=10)[0]:
        print(location["query_location"])


def generate_search_zones(
    center_lat: float,
    center_lon: float,
    spacing_km: float = 10.0,
    rows: int = 3,
    columns: int = 3,
    radius_m: int = 8000,
) -> list[dict]:
    """Generate deterministic overlapping search zones around a city center."""
    import math

    if not (-90 <= center_lat <= 90):
        raise ValueError("Invalid center latitude")
    if not (-180 <= center_lon <= 180):
        raise ValueError("Invalid center longitude")
    if spacing_km <= 0 or radius_m <= 0:
        raise ValueError("Spacing and radius must be positive")
    if rows < 1 or columns < 1 or rows > 15 or columns > 15:
        raise ValueError("Rows and columns must be between 1 and 15")

    zones = []
    lat_step = spacing_km / 111.32
    lon_scale = max(abs(math.cos(math.radians(center_lat))), 0.01)
    lon_step = spacing_km / (111.32 * lon_scale)

    for row in range(rows):
        north_offset = (row - (rows - 1) / 2) * lat_step

        for column in range(columns):
            east_offset = (column - (columns - 1) / 2) * lon_step

            zones.append({
                "zone_id": f"r{row + 1}c{column + 1}",
                "latitude": round(center_lat + north_offset, 6),
                "longitude": round(center_lon + east_offset, 6),
                "radius_m": radius_m,
            })

    return zones
