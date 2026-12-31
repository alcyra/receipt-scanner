import io
import pandas as pd
from PIL import Image
from pydantic import BaseModel, Field
import streamlit as st
from google import genai
from google.genai import types


# 1. Define the structured output schema for the receipt
class LineItem(BaseModel):
    item: str = Field(description="Printed or handwritten item name in Nama Barang")
    qty: int = Field(description="Integer quantity from QTY column")
    unit_price: int = Field(description="Integer unit price in Rupiah from Harga Satuan")
    line_total: int = Field(description="Integer written total in Rupiah from Jumlah")


class Receipt(BaseModel):
    items: list[LineItem] = Field(description="Only rows that have numbers filled in")
    written_total: int = Field(description="Integer grand total from TOTAL (Rp) box")


st.set_page_config(page_title="Receipt Verifier", page_icon="🧾", layout="centered")
st.title("🧾 Laundry Receipt Verifier")
st.caption("Snap a photo or upload a receipt to check QTY × Harga Satuan and TOTAL.")

# Load API key from Streamlit secrets (or environment variable GEMINI_API_KEY)
api_key = st.secrets.get("GEMINI_API_KEY", None)
if not api_key:
    api_key = st.text_input("Enter Gemini API Key", type="password")

# 2. Phone camera or gallery upload
input_mode = st.radio("Input method", ["Take Photo (Camera)", "Upload Image"], horizontal=True)
img_file = (
    st.camera_input("Point at the receipt")
    if input_mode == "Take Photo (Camera)"
    else st.file_uploader("Upload receipt image", type=["jpg", "jpeg", "png"])
)

if img_file and api_key:
    image = Image.open(img_file)
    st.image(image, caption="Captured Receipt", use_container_width=True)

    if st.button("Verify Math", type="primary", use_container_width=True):
        with st.spinner("Reading handwriting and checking math..."):
            try:
                client = genai.Client(api_key=api_key)

                prompt = (
                    "Extract all filled-in rows from this Indonesian laundry receipt. "
                    "Ignore blank rows where QTY, Harga Satuan, and Jumlah are empty. "
                    "Watch out for handwritten zeroes (000) and crossed sevens (7). "
                    "Also extract the bottom TOTAL (Rp) value."
                )

                response = client.models.generate_content(
                    model="gemini-3.5-flash-lite",
                    contents=[image, prompt],
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=Receipt,
                        temperature=0.0,
                    ),
                )

                receipt = Receipt.model_validate_json(response.text)

                # 3. Verify line items and grand total
                rows = []
                calculated_grand_total = 0
                has_error = False

                for entry in receipt.items:
                    expected = entry.qty * entry.unit_price
                    is_ok = expected == entry.line_total
                    if not is_ok:
                        has_error = True
                    calculated_grand_total += entry.line_total

                    rows.append({
                        "Nama Barang": entry.item,
                        "QTY": entry.qty,
                        "Harga Satuan": f"{entry.unit_price:,}",
                        "Written Jumlah": f"{entry.line_total:,}",
                        "Expected Jumlah": f"{expected:,}",
                        "Status": "✅ OK" if is_ok else f"❌ Mismatch ({expected - entry.line_total:+,})",
                    })

                df = pd.DataFrame(rows)
                st.subheader("Line Item Check")
                st.dataframe(df, use_container_width=True, hide_index=True)

                total_ok = calculated_grand_total == receipt.written_total
                st.subheader("Grand Total Check")
                col1, col2 = st.columns(2)
                col1.metric("Written TOTAL", f"Rp {receipt.written_total:,}")
                col2.metric(
                    "Sum of Jumlah",
                    f"Rp {calculated_grand_total:,}",
                    delta=None if total_ok else f"{calculated_grand_total - receipt.written_total:+,}",
                )

                if not has_error and total_ok:
                    st.success("All calculations are correct!")
                else:
                    st.error("Discrepancy found! Please double-check the highlighted values above.")

            except Exception as e:
                st.error(f"Error processing receipt: {e}")