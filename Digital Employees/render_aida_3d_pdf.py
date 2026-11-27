import os
import subprocess

edge_bin = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
base_dir = r'C:\Users\vanya\Antigravity Projects\Corporate\AI Admin\Digital Employees'

html_file = os.path.join(base_dir, 'aida_digital_employees_3d.html')
pdf_file = os.path.join(base_dir, 'Цифровая_Администрация_АИДА_3D.pdf')
png_file = os.path.join(base_dir, 'Цифровая_Администрация_АИДА_3D.png')

html_url = 'file:///' + html_file.replace('\\', '/')

print(f"Rendering HTML -> PDF: {pdf_file}")
cmd_pdf = [
    edge_bin,
    '--headless',
    '--disable-gpu',
    '--no-pdf-header-footer',
    f'--print-to-pdf={pdf_file}',
    html_url
]
res_pdf = subprocess.run(cmd_pdf, capture_output=True, text=True)
print("PDF exit code:", res_pdf.returncode)

print(f"Rendering HTML -> PNG: {png_file}")
cmd_png = [
    edge_bin,
    '--headless',
    '--disable-gpu',
    '--force-device-scale-factor=1.5',
    '--window-size=1414,1000',
    '--hide-scrollbars',
    f'--screenshot={png_file}',
    html_url
]
res_png = subprocess.run(cmd_png, capture_output=True, text=True)
print("PNG exit code:", res_png.returncode)

if os.path.exists(pdf_file) and os.path.exists(png_file):
    print("SUCCESS: Both PDF and PNG rendered successfully!")
    print(f"PDF size: {os.path.getsize(pdf_file)} bytes")
    print(f"PNG size: {os.path.getsize(png_file)} bytes")
else:
    print("FAILED: Output files missing!")
