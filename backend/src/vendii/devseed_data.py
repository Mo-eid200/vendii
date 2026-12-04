"""Demo listings for local development (validated against the compiled seed catalog in tests)."""

DEMO_PASSWORD = "vendii-demo-2026"  # noqa: S105 - public demo account, dev only

REAL_ESTATE = [
    ("Bright 2+1 apartment in Blloku with balcony", "al.tirana.tirana.blloku", (41.3189, 19.8172), "sale", 185_000_00,
     {"area_m2": 96, "bedrooms": 2, "bathrooms": 2, "floor": 5, "total_floors": 9, "furnishing": "fully_furnished",
      "condition": "renovated", "heating": "central", "has_elevator": True, "has_balcony": True, "views": ["city"],
      "ownership_doc": "certificate"}),
    ("Apartament 1+1 në Komunën e Parisit", "al.tirana.tirana.komuna_parisit", (41.3165, 19.8013), "rent_long", 650_00,
     {"area_m2": 62, "bedrooms": 1, "bathrooms": 1, "floor": 3, "furnishing": "fully_furnished", "has_elevator": True}),
    ("Sea-view studio on Durrës beach", "al.durres.durres.plazh", (41.3045, 19.4785), "rent_short", 55_00,
     {"area_m2": 38, "bedrooms": 0, "bathrooms": 1, "max_guests": 3, "views": ["sea"], "amenities": ["wifi", "air_conditioning"]}),
    ("Family house with garden in Selitë", "al.tirana.tirana.selite", (41.3050, 19.8160), "sale", 320_000_00,
     {"area_m2": 210, "bedrooms": 4, "bathrooms": 3, "has_parking": True, "condition": "good", "year_built": 2012}),
    ("Villa with pool near Lungomare", "al.vlore.vlore.lungomare", (40.4380, 19.4960), "sale", 690_000_00,
     {"area_m2": 340, "bedrooms": 5, "bathrooms": 4, "views": ["sea"], "has_parking": True, "condition": "new"}),
]
CARS = [
    ("vehicles.cars", "BMW X5 xDrive30d 2019", 38_500_00,
     {"make": "bmw", "model": "x5", "year": 2019, "mileage_km": 98000, "fuel_type": "diesel", "transmission": "automatic",
      "body_type": "suv", "customs_cleared": True, "power_kw": 195}),
    ("vehicles.cars", "Volkswagen Golf 7 1.6 TDI", 9_800_00,
     {"make": "volkswagen", "model": "golf", "year": 2016, "mileage_km": 164000, "fuel_type": "diesel",
      "transmission": "manual", "body_type": "hatchback", "customs_cleared": True}),
    ("vehicles.electric_vehicles.electric_cars", "Tesla Model 3 Long Range", 29_900_00,
     {"make": "tesla", "model": "model_3", "year": 2021, "mileage_km": 52000, "fuel_type": "electric",
      "transmission": "automatic", "battery_kwh": 75, "range_km": 560}),
]
