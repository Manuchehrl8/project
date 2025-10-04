import os
import tempfile
from flask import Flask, render_template, request, redirect, send_file, flash, session
from werkzeug.utils import secure_filename
from PIL import Image
import pytesseract

app = Flask(__name__)
app.secret_key = 'supersecretkey'
UPLOAD_FOLDER = tempfile.gettempdir()
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'tiff', 'tif', 'bmp'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def check_file(file_path):
    result = {'status': 'Можно печатать', 'details': [], 'violations': []}
    try:
        img = Image.open(file_path)
        file_size = os.path.getsize(file_path) / (1024 * 1024)
        if file_size > 100:
            result['violations'].append('Размер файла превышает 100 МБ')
        if img.mode != 'CMYK':
            result['violations'].append('Цветовое пространство не CMYK')
        dpi_x, dpi_y = img.info.get('dpi', (72, 72))
        width_mm = (img.width / dpi_x) * 25.4
        height_mm = (img.height / dpi_y) * 25.4
        required_width_with_bleed = 110
        required_height_with_bleed = 80
        if width_mm < required_width_with_bleed or height_mm < required_height_with_bleed:
            result['violations'].append(f'Недостаточный размер с учётом вылетов. Требуется: {required_width_with_bleed}×{required_height_with_bleed} мм, текущий: {width_mm:.1f}×{height_mm:.1f} мм')
        if dpi_x < 300 or dpi_y < 300:
            result['violations'].append(f'Низкое разрешение: {dpi_x}×{dpi_y} dpi (требуется минимум 300 dpi)')
        if not result['violations']:
            text_violations = check_text_regions(img, dpi_x, dpi_y)
            if text_violations:
                result['violations'].extend(text_violations)
        if result['violations']:
            result['status'] = 'Нельзя печатать'
            result['details'] = '; '.join(result['violations'])
        else:
            result['details'] = 'Все требования соблюдены'
        img.close()
    except Exception as e:
        result['status'] = 'Ошибка проверки'
        result['details'] = f'Ошибка при обработке файла: {str(e)}'
    return result

def check_text_regions(img, dpi_x, dpi_y):
    try:
        gray = img.convert('RGB') if img.mode != 'RGB' else img
        data = pytesseract.image_to_data(gray, output_type=pytesseract.Output.DICT)
        violations = []
        safe_margin_px_x = 5 * dpi_x / 25.4
        safe_margin_px_y = 5 * dpi_y / 25.4
        for i in range(len(data['text'])):
            text = data['text'][i].strip()
            if text and int(data['conf'][i]) > 30:
                x = data['left'][i]
                y = data['top'][i]
                w = data['width'][i]
                h = data['height'][i]
                distances = [x, y, img.width-(x+w), img.height-(y+h)]
                min_distance = min(distances)
                if min_distance < safe_margin_px_x:
                    violations.append(f"Текст '{text[:20]}{'...' if len(text) > 20 else ''}' слишком близко к краю (мин. расстояние: {min_distance/ dpi_x * 25.4:.1f} мм)")
        return violations
    except Exception as e:
        return [f'Ошибка при проверке текста: {str(e)}']

@app.route('/', methods=['GET', 'POST'])
def index():
    if 'all_results' not in session:
        session['all_results'] = {}

    if request.method == 'POST':
        files_to_check = []

        # Загрузка отдельного файла
        single_file = request.files.get('single_file')
        if single_file and allowed_file(single_file.filename):
            filename = secure_filename(single_file.filename)
            path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            single_file.save(path)
            files_to_check.append(path)

        # Загрузка папки
        folder_files = request.files.getlist('folder_files')
        for file in folder_files:
            if file and allowed_file(file.filename):
                filename = secure_filename(file.filename)
                path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                file.save(path)
                files_to_check.append(path)

        # Проверка всех файлов и накопление результатов в сессии
        all_results = session['all_results']
        for path in files_to_check:
            all_results[os.path.basename(path)] = check_file(path)
        session['all_results'] = all_results
        session.modified = True

    results = session.get('all_results', {})

    # Создание отчёта
    if results:
        report_path = os.path.join(tempfile.gettempdir(), 'report.txt')
        with open(report_path, 'w', encoding='utf-8') as f:
            f.write('Отчёт о проверке изображений для печати\n')
            f.write('='*50 + '\n\n')
            printable_count = 0
            total_count = len(results)
            for filename, result in results.items():
                f.write(f'Файл: {filename}\n')
                f.write(f'Статус: {result["status"]}\n')
                f.write(f'Детали: {result["details"]}\n')
                if result['status'] == 'Можно печатать':
                    printable_count += 1
                f.write('-'*50 + '\n')
            f.write(f'\nИтог: {printable_count} из {total_count} файлов можно печатать\n')
        report_file = report_path
    else:
        report_file = None

    return render_template('index.html', results=results, report_file=report_file)

@app.route('/download_report')
def download_report():
    report_path = os.path.join(tempfile.gettempdir(), 'report.txt')
    if os.path.exists(report_path):
        return send_file(report_path, as_attachment=True)
    else:
        flash('Отчёт ещё не создан')
        return redirect('/')

if __name__ == '__main__':
    app.run(host='127.0.0.1', port=5000, debug=True, use_reloader=False)