# File: logic/sales_manager.py (Full Code)

class SalesManager:
    def validate_item(self, qty_str, rate_str):
        """
        Check karega ke inputs numbers hain ya nahi.
        Returns: (IsValid, Data/ErrorMsg)
        """
        try:
            # Agar khali hai
            if not qty_str or not rate_str:
                return False, "Quantity aur Rate likhna zaroori hai."

            qty = float(qty_str)
            rate = float(rate_str)
            
            if qty <= 0:
                return False, "Quantity 0 se zyada honi chahiye."
            if rate < 0:
                return False, "Rate negative nahi ho sakta."
                
            return True, (qty, rate)
        except ValueError:
            return False, "Ghalat Format! Sirf numbers (ginti) likhein."

    def calculate_line_item(self, item_id, name, item_type, qty, rate, cp, is_return):
        """
        Single item ka total aur profit calculate karta hai.
        """
        try:
            qty = float(qty)
            rate = float(rate)
            cp = float(cp)
        except:
            return None # Should not happen if validated

        total = qty * rate
        
        # Profit Calculation: (Selling Price - Cost Price) * Qty
        profit = (rate - cp) * qty

        # Handle Return Mode (Agar Return hai to sab negative hoga)
        if is_return:
            total = -abs(total)   # Amount minus mein
            qty = -abs(qty)       # Quantity minus mein
            profit = -abs(profit) # Profit bhi wapis (Loss)

        return {
            "id": item_id,
            "name": name,
            "type": item_type,
            "qty": qty,
            "rate": rate,
            "total": total,
            "cp": cp,
            "profit": profit,
            "is_return": is_return
        }

    def calculate_cart_totals(self, cart, shipping=0.0, prev_balance=0.0, paid=0.0):
        """
        Poore Bill ka Grand Total banata hai.
        Safe Calculation (Crash Proof).
        """
        try:
            shipping = float(shipping)
            prev_balance = float(prev_balance)
            paid = float(paid)
        except:
            shipping = 0.0
            prev_balance = 0.0
            paid = 0.0

        # 1. Bill Total (Items ka sum)
        bill_total = sum(item['total'] for item in cart)
        
        # 2. Grand Total (Bill + Shipping)
        grand_total = bill_total + shipping
        
        # 3. Net Payable (Grand Total + Purana Udhaar)
        net_payable = grand_total + prev_balance

        # 4. Closing Balance (Net Payable - Abhi jo pay kiya)
        closing_balance = net_payable - paid

        return {
            "bill_total": round(bill_total, 2),
            "grand_total": round(grand_total, 2),
            "net_payable": round(net_payable, 2),
            "closing_balance": round(closing_balance, 2)
        }