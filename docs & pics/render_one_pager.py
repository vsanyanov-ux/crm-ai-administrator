import os
import subprocess
import shutil

def render():
    edge_bin = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
    base_dir = os.path.dirname(os.path.abspath(__file__))

    tasks = [
        ('one_pager_bot_capabilities.html', 'ai_bot_capabilities_one_pager.pdf', 'ai_bot_capabilities_one_pager.png'),
        ('one_pager_work_sim.html', 'why_work_sim_benefits.pdf', 'why_work_sim_benefits.png'),
        ('one_pager_minimal.html', 'why_work_sim_minimal.pdf', 'why_work_sim_minimal.png')
    ]

    for html_file, pdf_file, png_file in tasks:
        html_path = os.path.join(base_dir, html_file).replace('\\', '/')
        pdf_path = os.path.join(base_dir, pdf_file)
        png_path = os.path.join(base_dir, png_file)

        print(f"Rendering {html_file} -> {pdf_file}...")
        cmd_pdf = [
            edge_bin,
            '--headless',
            '--disable-gpu',
            '--no-pdf-header-footer',
            f'--print-to-pdf={pdf_path}',
            f'file:///{html_path}'
        ]
        subprocess.run(cmd_pdf, capture_output=True)

        print(f"Rendering {html_file} -> {png_file}...")
        cmd_png = [
            edge_bin,
            '--headless',
            '--disable-gpu',
            '--force-device-scale-factor=1.5',
            '--window-size=1000,1414',
            '--hide-scrollbars',
            f'--screenshot={png_path}',
            f'file:///{html_path}'
        ]
        subprocess.run(cmd_png, capture_output=True)

        print(f"Done {html_file}! Saved {pdf_file} and {png_file}.")

if __name__ == '__main__':
    render()
