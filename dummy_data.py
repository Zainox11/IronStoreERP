import os
from database.db_manager import DatabaseManager

# Database connect karo
if not os.path.exists("database"):
    os.makedirs("database")

db = DatabaseManager("database/store_data.db")

print("🔄 Purana test data saaf kar raha hoon... (Agar hua to)")
# Optional: Agar aap chahte hain ke purana data udd jaye to uncomment karein:
# db.execute_query("DELETE FROM inventory")
# db.execute_query("DELETE FROM suppliers")
# db.execute_query("DELETE FROM customers")

print("🛠 Suppliers add kar raha hoon...")
suppliers = [
    ("Bilal Steel Mills", "0300-1234567"),
    ("Pak PVC Factory", "0321-9876543"),
    ("Asim Hardware Wholesaler", "0333-5555555")
]

# Note: add_item khud hi supplier bana deta hai, lekin hum alag se list rakhte hain
for name, phone in suppliers:
    db.check_and_add_supplier(name, phone)

print("📦 Inventory Items add kar raha hoon...")

# --- 1. HARDWARE (Qty wala item) ---
# Name, Cat, Type, Gauge, Size, CP, SP, Qty, Feet, Weight, W/Ft, Alert, SupName, SupPhone
items_hardware = [
    ("Door Lock (China)", "Locks", "Hardware", "", "", 450, 650, 50, 0, 0, 0, 5, "Asim Hardware Wholesaler", "0333-5555555"),
    ("Paint Brush 4 Inch", "Paint", "Hardware", "", "", 120, 180, 100, 0, 0, 0, 10, "Asim Hardware Wholesaler", "0333-5555555"),
    ("Hammer 500g", "Tools", "Hardware", "", "", 250, 400, 30, 0, 0, 0, 5, "Asim Hardware Wholesaler", "0333-5555555"),
]

# --- 2. PIPES (Length wala item) ---
# Logic: CP aur SP "Per Pipe" hota hai inventory mein
items_pipe = [
    # Name: PVC 4 inch | Cost: 50/ft * 20ft = 1000 | Sale: 1200 | Stock: 100 Pipes
    ("PVC Pipe 4 Inch", "Plumbing", "Pipe", "B-Class", "", 1000, 1200, 100, 0, 0, 0, 20, "Pak PVC Factory", "0321-9876543"),
    # Name: GI Pipe 1 inch | Cost: 80/ft * 20ft = 1600 | Sale: 1800 | Stock: 50 Pipes
    ("GI Pipe 1 Inch", "Plumbing", "Round Pipe", "18 Gauge", "", 1600, 1800, 50, 0, 0, 0, 10, "Bilal Steel Mills", "0300-1234567"),
]

# --- 3. IRON (Weight wala item) ---
# Logic: CP aur SP "Per Kg" hota hai inventory mein. Stock "Kg" mein hota hai.
items_iron = [
    # Name: Iron Sheet | Cost: 250/kg | Sale: 280/kg | Stock: 1000 Kg
    ("Iron Sheet 4x8", "Sheets", "Iron", "16 Gauge", "", 250, 280, 0, 0, 1000, 0, 50, "Bilal Steel Mills", "0300-1234567"),
    # Name: Angle Iron | Cost: 240/kg | Sale: 270/kg | Stock: 500 Kg
    ("Angle Iron 1.5 Inch", "Angles", "Iron", "", "", 240, 270, 0, 0, 500, 0, 20, "Bilal Steel Mills", "0300-1234567"),
]

all_items = items_hardware + items_pipe + items_iron

for item in all_items:
    db.add_item(*item)

print("👥 Customers add kar raha hoon...")
customers = [
    ("Ali Welder", "0301-1111111", "GT Road"),
    ("Bashir Contractor", "0302-2222222", "City Area"),
    ("Walk-in Customer", "", "")
]

for name, phone, address in customers:
    db.get_or_create_customer(name, phone, address)

print("✅ MUBARIK HO! Dummy Data add ho gaya hai.")
print("Ab 'main.py' chala kar check karein.")