import win32ui
import win32print
from datetime import datetime

class ThermalPrinter:
    def __init__(self, printer_name=None):
        """
        Initialize thermal printer.
        
        Args:
            printer_name (str, optional): Specific printer name. 
                If None, uses Windows default printer.
        """
        self.printer_name = printer_name
        if not self.printer_name:
            try:
                self.printer_name = win32print.GetDefaultPrinter()
            except:
                self.printer_name = None

    def print_receipt(self, bill_id, cart_items, total_amount, paid=0, prev_bal=0, customer_name=""):
        """
        Print a receipt with comprehensive details.
        
        Args:
            bill_id (str/int): Bill number
            cart_items (list): List of dictionaries with 'name', 'qty', 'rate', 'total'
            total_amount (float): Total bill amount
            paid (float): Amount paid
            prev_bal (float): Previous balance
            customer_name (str): Customer name
        
        Returns:
            tuple: (success, message)
        """
        # Validate printer
        if not self.printer_name:
            return False, "Error: No printer found. Please set default printer in Windows."

        try:
            # --- Printer Setup ---
            hDC = win32ui.CreateDC()
            hDC.CreatePrinterDC(self.printer_name)
            hDC.StartDoc(f"Bill_{bill_id}")
            hDC.StartPage()

            # --- Font & Layout Settings ---
            font_size = 35  # Optimized for thermal printers
            line_height = 40
            margin_x = 45   # Prevent left-side cutting
            
            # Use Arial for better Star printer compatibility
            font = win32ui.CreateFont({
                "name": "Arial",
                "height": font_size,
                "weight": 700,  # Bold
            })
            hDC.SelectObject(font)

            # Initialize coordinates
            x = margin_x
            y = 20

            # --- SHOP HEADER ---
            shop_name = "ZAIN ZAHID TRADERS"
            shop_type = "Iron & Hardware Store"
            address = "Main Bazar, Gujrat"
            phone = "Cell: 0300-1234567"
            date_time = datetime.now().strftime("%d-%m-%Y %I:%M %p")

            # Center alignment for header
            header_x = x  # Can adjust for centering if needed
            
            hDC.TextOut(header_x, y, shop_name)
            y += line_height
            hDC.TextOut(header_x, y, shop_type)
            y += line_height
            hDC.TextOut(header_x, y, address)
            y += line_height
            hDC.TextOut(header_x, y, phone)
            y += line_height
            
            # Separator
            hDC.TextOut(x, y, "-" * 32)
            y += line_height

            # --- BILL INFO ---
            hDC.TextOut(x, y, f"Bill: #{bill_id}")
            y += line_height
            hDC.TextOut(x, y, f"Date: {date_time}")
            y += line_height
            
            if customer_name and customer_name.strip():
                hDC.TextOut(x, y, f"Cust: {customer_name[:20]}")  # Truncate long names
                y += line_height
            
            hDC.TextOut(x, y, "-" * 32)
            y += line_height

            # --- ITEMS TABLE HEADER ---
            # Format: Item........ Qty x Rate = Total
            header_format = f"{'Item':<15} {'Qty':>3}x{'Rate':>6} {'Total':>8}"
            hDC.TextOut(x, y, header_format)
            y += line_height
            hDC.TextOut(x, y, "-" * 32)
            y += line_height

            # --- ITEMS LIST ---
            for item in cart_items:
                # Truncate long item names
                name = item['name'][:15] if len(item['name']) > 15 else item['name']
                
                # Extract values with type safety
                qty = int(float(item.get('qty', item.get('qty_sold', 0))))
                rate = int(float(item.get('rate', 0)))
                total = int(float(item.get('total', 0)))
                
                # Format line
                line = f"{name:<15} {qty:>3}x{rate:>6} {total:>8}"
                hDC.TextOut(x, y, line)
                y += line_height

            # --- SEPARATOR ---
            hDC.TextOut(x, y, "-" * 32)
            y += line_height

            # --- TOTALS SECTION ---
            # Calculate net payable
            net_payable = round((total_amount + prev_bal) - paid, 2)
            
            # Format all amounts as integers for cleaner display
            hDC.TextOut(x, y, f"Total Bill:    {int(total_amount):>8}")
            y += line_height
            
            if prev_bal != 0:
                hDC.TextOut(x, y, f"Prev Balance:  {int(prev_bal):>8}")
                y += line_height
            
            if paid != 0:
                hDC.TextOut(x, y, f"Paid:          {int(paid):>8}")
                y += line_height
            
            if net_payable != 0:
                hDC.TextOut(x, y, f"Net Payable:   {int(net_payable):>8}")
                y += line_height

            # --- SEPARATOR ---
            hDC.TextOut(x, y, "-" * 32)
            y += line_height * 1.5

            # --- FOOTER ---
            hDC.TextOut(x + 40, y, "Thank You!")
            y += line_height
            hDC.TextOut(x + 20, y, "No Return Without Original Bill")
            y += line_height
            
            # Optional: Add terms and conditions
            hDC.TextOut(x, y, "Terms: 7 Days Credit")
            y += line_height

            # --- FINISH PRINTING ---
            hDC.EndPage()
            hDC.EndDoc()
            hDC.DeleteDC()
            
            return True, "Receipt printed successfully"

        except Exception as e:
            return False, f"Print Error: {str(e)}"