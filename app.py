from flask import Flask, render_template, request, redirect, url_for,jsonify, session, flash
import sqlite3
import subprocess
import threading
import time
import os
from werkzeug.utils import secure_filename
from datetime import datetime
from flask import send_from_directory
import os
UPLOAD_FOLDER = 'uploads'
ALLOWED_EXTENSIONS = {'pdf'}

app = Flask(__name__)  # ✅ First define app
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER  # ✅ Then use it
app.secret_key = 'your_secret_key_here'
DATABASE = 'lawyerdb.db'

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route('/upload_documents', methods=['POST'])
def upload_documents():
    if 'lawyer_id' not in session and 'assistant_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    
    if 'pdf_files' not in request.files:
        return jsonify({'error': 'No files selected'}), 400
    
    document_type = request.form.get('document_type')
    custom_filename = request.form.get('custom_filename', '').strip()  # Get custom name
    
    if not document_type or document_type not in ['civil', 'criminal']:
        return jsonify({'error': 'Invalid document type'}), 400
    
    if not custom_filename:
        return jsonify({'error': 'Filename is required'}), 400
    
    files = request.files.getlist('pdf_files')
    uploaded_files = []
    
    uploaded_by = session.get('assistant_id') or session.get('lawyer_id')
    is_lawyer = 'lawyer_id' in session
    
    upload_folder = os.path.join(app.config['UPLOAD_FOLDER'], document_type)
    os.makedirs(upload_folder, exist_ok=True)
    
    conn = get_db_connection()
    
    try:
        for file in files:
            if file.filename == '':
                continue
                
            if file and allowed_file(file.filename):
                original_filename = secure_filename(file.filename)
                
                # Use custom filename (ensure unique by appending timestamp if needed)
                file_ext = os.path.splitext(original_filename)[1]  # Keep original extension
                final_filename = f"{custom_filename}{file_ext}"
                
                # Check for duplicates
                counter = 1
                while os.path.exists(os.path.join(upload_folder, final_filename)):
                    final_filename = f"{custom_filename}_{counter}{file_ext}"
                    counter += 1
                
                filepath = os.path.join(upload_folder, final_filename)
                file.save(filepath)
                filesize = round(os.path.getsize(filepath) / 1024)
                
                conn.execute('''
                    INSERT INTO document 
                    (filename, original_filename, filepath, filesize, document_type, uploaded_by, upload_date, is_lawyer_upload)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    final_filename,
                    original_filename,
                    filepath,
                    filesize,
                    document_type,
                    uploaded_by,
                    datetime.now(),
                    is_lawyer
                ))
                
                uploaded_files.append({
                    'saved_as': final_filename,
                    'original_name': original_filename,
                    'size': filesize,
                    'document_type': document_type
                })
        
        conn.commit()
        return jsonify({
            'message': f'Successfully uploaded {len(uploaded_files)} files',
            'uploaded_files': uploaded_files
        })
        
    except Exception as e:
        conn.rollback()
        for file_info in uploaded_files:
            if os.path.exists(file_info['filepath']):
                os.remove(file_info['filepath'])
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ['pdf']

# Add this right after your app configuration
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

# Initialize database
def init_db():
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    
    # Create tables if they don't exist
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS lawyers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS assistants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            age INTEGER NOT NULL,
            gender TEXT NOT NULL,
            address TEXT NOT NULL,
            contact TEXT NOT NULL,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            created_by INTEGER,
            password_change_required BOOLEAN DEFAULT 1,
            FOREIGN KEY (created_by) REFERENCES lawyers (id)
        )
    ''')
    
    # In your init_db() function, modify the document table:
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS document (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT NOT NULL,
            original_filename TEXT NOT NULL,
            filepath TEXT NOT NULL,
            filesize INTEGER NOT NULL,
            document_type TEXT NOT NULL CHECK (document_type IN ('civil', 'criminal')),
            uploaded_by INTEGER NOT NULL,
            upload_date DATETIME NOT NULL,
            is_lawyer_upload BOOLEAN DEFAULT 0,
            FOREIGN KEY (uploaded_by) REFERENCES lawyers(id) ON DELETE CASCADE,
            FOREIGN KEY (uploaded_by) REFERENCES assistants(id) ON DELETE CASCADE
        )
    ''')
    # Check if admin lawyer exists
    cursor.execute("SELECT * FROM lawyers WHERE username = 'Admin'")
    if not cursor.fetchone():
        cursor.execute("INSERT INTO lawyers (username, password) VALUES (?, ?)", 
                      ('Admin', 'admin@123'))
    
    conn.commit()
    conn.close()

init_db()

# Database connection helper
def get_db_connection():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

# Routes
@app.route('/')
def main_page():
    return render_template('main.html')

@app.route('/lawyer_login', methods=['GET', 'POST'])
def lawyer_login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        conn = get_db_connection()
        lawyer = conn.execute('SELECT * FROM lawyers WHERE username = ?', (username,)).fetchone()
        conn.close()
        
        if lawyer and lawyer['password'] == password:
            session['lawyer_id'] = lawyer['id']
            session['username'] = lawyer['username']
            return redirect(url_for('lawyer_dashboard'))
        else:
            flash('Invalid username or password', 'error')
    
    return render_template('lawyer_login.html')

@app.route('/lawyer_dashboard')
def lawyer_dashboard():
    if 'lawyer_id' not in session:
        return redirect(url_for('lawyer_login'))
    
    return render_template('lawyer_dashboard.html', username=session['username'])

@app.route('/add_assistant', methods=['GET', 'POST'])
def add_assistant():
    if 'lawyer_id' not in session:
        return redirect(url_for('lawyer_login'))
    
    if request.method == 'POST':
        name = request.form['name']
        age = request.form['age']
        gender = request.form['gender']
        address = request.form['address']
        contact = request.form['contact']
        username = request.form['username']
        password = request.form['password']
        
        conn = get_db_connection()
        try:
            conn.execute('''
                INSERT INTO assistants 
                (name, age, gender, address, contact, username, password, created_by, password_change_required)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
            ''', (name, age, gender, address, contact, username, password, session['lawyer_id']))
            conn.commit()
            flash('Assistant added successfully! They will need to change their password on first login.', 'success')
        except sqlite3.IntegrityError:
            flash('Username already exists', 'error')
        finally:
            conn.close()
        
        return redirect(url_for('add_assistant'))
    
    return render_template('add_assistant.html')

@app.route('/assistant_login', methods=['GET', 'POST'])
def assistant_login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        conn = get_db_connection()
        assistant = conn.execute('SELECT * FROM assistants WHERE username = ?', (username,)).fetchone()
        conn.close()
        
        if assistant and assistant['password'] == password:
            if assistant['password_change_required']:
                session['temp_assistant_id'] = assistant['id']
                return redirect(url_for('change_password'))
            
            session['assistant_id'] = assistant['id']
            session['assistant_name'] = assistant['name']
            return redirect(url_for('assistant_dashboard'))
        else:
            flash('Invalid username or password', 'error')
    
    return render_template('assistant_login.html')

@app.route('/change_password', methods=['GET', 'POST'])
def change_password():
    if 'temp_assistant_id' not in session:
        return redirect(url_for('assistant_login'))
    
    if request.method == 'POST':
        new_password = request.form['new_password']
        confirm_password = request.form['confirm_password']
        
        if new_password != confirm_password:
            flash('Passwords do not match', 'error')
            return redirect(url_for('change_password'))
        
        if len(new_password) < 8:
            flash('Password must be at least 8 characters long', 'error')
            return redirect(url_for('change_password'))
        
        conn = get_db_connection()
        conn.execute('''
            UPDATE assistants 
            SET password = ?, password_change_required = 0 
            WHERE id = ?
        ''', (new_password, session['temp_assistant_id']))
        conn.commit()
        
        assistant = conn.execute('SELECT * FROM assistants WHERE id = ?', 
                               (session['temp_assistant_id'],)).fetchone()
        conn.close()
        
        session.pop('temp_assistant_id', None)
        session['assistant_id'] = assistant['id']
        session['assistant_name'] = assistant['name']
        flash('Password updated successfully!', 'success')
        return redirect(url_for('assistant_dashboard'))
    
    return render_template('change_password.html')

@app.route('/assistant_dashboard')
def assistant_dashboard():
    if 'assistant_id' not in session:
        return redirect(url_for('assistant_login'))
    
    conn = get_db_connection()
    assistant = conn.execute('SELECT * FROM assistants WHERE id = ?', 
                           (session['assistant_id'],)).fetchone()
    conn.close()
    
    if not assistant:
        session.clear()
        return redirect(url_for('assistant_login'))
    
    return render_template('assistant_dashboard.html', 
                         name=assistant['name'],
                         username=assistant['username'])

@app.route('/view_assistants')
def view_assistants():
    if 'lawyer_id' not in session:
        return redirect(url_for('lawyer_login'))
    
    conn = get_db_connection()
    assistants = conn.execute('SELECT * FROM assistants WHERE created_by = ?', (session['lawyer_id'],)).fetchall()
    conn.close()
    
    return render_template('view_assistants.html', assistants=assistants)

@app.route('/delete_assistant/<int:assistant_id>', methods=['POST'])
def delete_assistant(assistant_id):
    if 'lawyer_id' not in session:
        return redirect(url_for('lawyer_login'))

    conn = get_db_connection()
    conn.execute('DELETE FROM assistants WHERE id = ? AND created_by = ?', (assistant_id, session['lawyer_id']))
    conn.commit()
    conn.close()
    
    flash('Assistant deleted successfully.', 'success')
    return redirect(url_for('view_assistants'))

@app.route('/document_chatbot')
def document_chatbot():
    if 'lawyer_id' not in session:
        return redirect(url_for('lawyer_login'))
    
    if not hasattr(app, 'streamlit_process'):
        def run_streamlit():
            app.streamlit_process = subprocess.Popen(
                ['streamlit', 'run', 'main.py', '--server.port=8501', '--server.headless=true'],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE
            )
        
        threading.Thread(target=run_streamlit).start()
        time.sleep(3)
    
    return redirect('http://localhost:8501')



@app.route('/view_documents')
def view_documents():
    if 'lawyer_id' not in session:
        return redirect(url_for('lawyer_login'))
    
    # Get available document categories from the database
    conn = get_db_connection()
    try:
        # Query for distinct document types that belong to this lawyer's assistants
        categories = conn.execute('''
            SELECT DISTINCT document_type FROM document 
            WHERE uploaded_by IN (
                SELECT id FROM assistants WHERE created_by = ?
            )
        ''', (session['lawyer_id'],)).fetchall()
        
        # Convert Row objects to simple list of category names
        category_list = [row['document_type'] for row in categories if row['document_type']]
        
        # Always include both civil and criminal categories even if empty
        all_categories = ['civil', 'criminal']
        valid_categories = [cat for cat in all_categories if cat in category_list]
        
    except sqlite3.Error as e:
        print(f"Database error: {e}")
        valid_categories = []
    finally:
        conn.close()
    
    return render_template('view_documents.html', categories=valid_categories)

@app.route('/view_documents_assistant')
def view_documents_assistant():
    if 'assistant_id' not in session:  # Fixed typo here
        return redirect(url_for('assistant_login'))
    
    conn = get_db_connection()
    try:
        # First get the lawyer who created this assistant
        assistant = conn.execute('SELECT created_by FROM assistants WHERE id = ?', 
                               (session['assistant_id'],)).fetchone()
        
        if not assistant or not assistant['created_by']:
            flash('No associated lawyer found', 'error')
            return redirect(url_for('assistant_dashboard'))
        
        # Now query for document types from this lawyer's team
        categories = conn.execute('''
            SELECT DISTINCT document_type FROM document 
            WHERE uploaded_by IN (
                SELECT id FROM assistants WHERE created_by = ?
            ) OR uploaded_by = ?
        ''', (assistant['created_by'], session['assistant_id'])).fetchall()
        
        # Convert Row objects to simple list of category names
        category_list = [row['document_type'] for row in categories if row['document_type']]
        
        # Always include both civil and criminal categories even if empty
        all_categories = ['civil', 'criminal']
        valid_categories = [cat for cat in all_categories if cat in category_list]
        
    except sqlite3.Error as e:
        print(f"Database error: {e}")
        flash('Database error occurred', 'error')
        valid_categories = []
    finally:
        conn.close()
    
    return render_template('view_documents.html', 
                         categories=valid_categories,
                         is_assistant=True)


@app.route('/view_documents/<category>')
def view_documents_category(category):
    # Check for either lawyer or assistant session
    if 'lawyer_id' not in session and 'assistant_id' not in session:
        return redirect(url_for('lawyer_login' if 'lawyer_id' not in session else 'assistant_login'))
    
    if category not in ['civil', 'criminal']:
        flash('Invalid document category', 'error')
        return redirect(url_for('view_documents' if 'lawyer_id' in session else 'view_documents_assistant'))
    
    conn = get_db_connection()
    try:
        # Determine if we're querying for a lawyer or assistant
        if 'lawyer_id' in session:
            # Lawyer view - show all documents from their assistants
            query = '''
                SELECT 
                    d.id, 
                    d.filename, 
                    d.original_filename, 
                    d.filesize, 
                    d.upload_date, 
                    CASE 
                        WHEN d.is_lawyer_upload = 1 THEN l.username
                        ELSE a.name
                    END as uploaded_by,
                    d.filepath,
                    d.is_lawyer_upload
                FROM document d
                LEFT JOIN assistants a ON d.uploaded_by = a.id AND d.is_lawyer_upload = 0
                LEFT JOIN lawyers l ON d.uploaded_by = l.id AND d.is_lawyer_upload = 1
                WHERE d.document_type = ? 
                AND (a.created_by = ? OR l.id = ?)
                ORDER BY d.upload_date DESC
            '''
            params = (category, session['lawyer_id'], session['lawyer_id'])
        else:
            # Assistant view - show documents from their lawyer's team
            # First get the lawyer who created this assistant
            lawyer = conn.execute('SELECT created_by FROM assistants WHERE id = ?', 
                                (session['assistant_id'],)).fetchone()
            if not lawyer:
                flash('No associated lawyer found', 'error')
                return redirect(url_for('assistant_dashboard'))
            
            query = '''
                SELECT 
                    d.id, 
                    d.filename, 
                    d.original_filename, 
                    d.filesize, 
                    d.upload_date, 
                    CASE 
                        WHEN d.is_lawyer_upload = 1 THEN l.username
                        ELSE a.name
                    END as uploaded_by,
                    d.filepath,
                    d.is_lawyer_upload
                FROM document d
                LEFT JOIN assistants a ON d.uploaded_by = a.id AND d.is_lawyer_upload = 0
                LEFT JOIN lawyers l ON d.uploaded_by = l.id AND d.is_lawyer_upload = 1
                WHERE d.document_type = ? 
                AND (a.created_by = ? OR d.uploaded_by = ? OR l.id = ?)
                ORDER BY d.upload_date DESC
            '''
            params = (category, lawyer['created_by'], session['assistant_id'], lawyer['created_by'])
        
        db_docs = conn.execute(query, params).fetchall()
        
        # Also check filesystem directly for any missing files
        upload_dir = os.path.join(app.config['UPLOAD_FOLDER'], category)
        fs_files = []
        if os.path.exists(upload_dir):
            fs_files = [f for f in os.listdir(upload_dir) 
                       if os.path.isfile(os.path.join(upload_dir, f)) and f.lower().endswith('.pdf')]
        
        # Combine results
        documents = []
        
        # Add documents from database
        for doc in db_docs:
            # Convert to datetime if it's a string
            if isinstance(doc['upload_date'], str):
                upload_date = datetime.strptime(doc['upload_date'], '%Y-%m-%d %H:%M:%S.%f')
            else:
                upload_date = doc['upload_date']
                
            documents.append({
                'id': doc['id'],
                'filename': doc['filename'],
                'original_filename': doc['original_filename'],
                'filesize': doc['filesize'],
                'upload_date': upload_date,
                'uploaded_by': doc['uploaded_by'],
                'filepath': doc['filepath'],
                'source': 'database',
                'is_lawyer_upload': doc['is_lawyer_upload']
            })
        
        # Add files from filesystem not in database
        for filename in fs_files:
            if filename not in [doc['filename'] for doc in documents]:
                filepath = os.path.join(upload_dir, filename)
                file_mtime = os.path.getmtime(filepath)
                documents.append({
                    'id': None,
                    'filename': filename,
                    'original_filename': filename,
                    'filesize': round(os.path.getsize(filepath) / 1024),
                    'upload_date': datetime.fromtimestamp(file_mtime),
                    'uploaded_by': 'System',
                    'filepath': filepath,
                    'source': 'filesystem',
                    'is_lawyer_upload': False
                })
        
        return render_template('document_category.html', 
                            category=category, 
                            documents=documents,
                            categories=['civil', 'criminal'],
                            is_lawyer='lawyer_id' in session)
    
    except sqlite3.Error as e:
        app.logger.error(f"Database error: {e}")
        flash('Database error occurred', 'error')
        return redirect(url_for('view_documents' if 'lawyer_id' in session else 'view_documents_assistant'))
    finally:
        conn.close()

@app.route('/uploads/<category>/<filename>')
def serve_pdf(category, filename):
    # Check for either lawyer or assistant session
    if 'lawyer_id' not in session and 'assistant_id' not in session:
        return redirect(url_for('lawyer_login' if 'lawyer_id' not in session else 'assistant_login'))
    
    if category not in ['civil', 'criminal']:
        abort(404)
    
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], category, filename)
    
    if not os.path.exists(filepath):
        # Check database as fallback
        conn = get_db_connection()
        
        if 'lawyer_id' in session:
            # Lawyer access check
            document = conn.execute('''
                SELECT d.filepath 
                FROM document d
                LEFT JOIN assistants a ON d.uploaded_by = a.id AND d.is_lawyer_upload = 0
                LEFT JOIN lawyers l ON d.uploaded_by = l.id AND d.is_lawyer_upload = 1
                WHERE d.filename = ? 
                AND d.document_type = ? 
                AND (a.created_by = ? OR l.id = ?)
            ''', (filename, category, session['lawyer_id'], session['lawyer_id'])).fetchone()
        else:
            # Assistant access check - get their lawyer first
            lawyer = conn.execute('SELECT created_by FROM assistants WHERE id = ?', 
                                 (session['assistant_id'],)).fetchone()
            if not lawyer:
                abort(403)
            
            document = conn.execute('''
                SELECT d.filepath 
                FROM document d
                LEFT JOIN assistants a ON d.uploaded_by = a.id AND d.is_lawyer_upload = 0
                LEFT JOIN lawyers l ON d.uploaded_by = l.id AND d.is_lawyer_upload = 1
                WHERE d.filename = ? 
                AND d.document_type = ? 
                AND (a.created_by = ? OR d.uploaded_by = ? OR l.id = ?)
            ''', (filename, category, lawyer['created_by'], session['assistant_id'], lawyer['created_by'])).fetchone()
        
        conn.close()
        
        if not document:
            abort(404)
        filepath = document['filepath']
    
    return send_from_directory(os.path.dirname(filepath), 
                             os.path.basename(filepath))



@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('main_page'))

if __name__ == '__main__':
    app.run(debug=True)