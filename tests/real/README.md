# Real annual reports

`nse_checks.csv` lists figures from the FY2024-25 annual reports of Infosys and TCS, prepared and checked by hand.
Total liabilities is not printed in either report; it is total assets minus total equity.

The PDFs are not stored in this repository (they are large and published by the companies). To run these tests,
download the FY2024-25 integrated annual reports and save them as:

    tests/real/infosys_fy2025.pdf
    tests/real/tcs_fy2025.pdf

Without them, `tests/test_real_reports.py` is skipped.
