# Klase: Learning Management System

Klase is a web-based learning management system where instructors run courses and students enroll, submit work and take part in discussions. It was built for **Information Management 2** at Cebu Institute of Technology – University (CSIT327, Group 7, BSIT 3) and covers the full cycle from requirements and design to a working Django app.

## Features

**For students**
- Register, log in and manage a profile with a photo and password
- Enroll in and withdraw from courses
- View course announcements, materials and assignments
- Submit assignment files before the deadline and see the grade and feedback
- Join course discussions

**For instructors**
- Create, edit and delete courses
- Post announcements with a rich-text editor
- Upload course materials
- Create assignments with a deadline and a maximum mark, and grade each submission
- Take part in course discussions
- Instructor accounts are created by an administrator

**For administrators**
- Manage students, instructors, courses and content through the Django admin portal

**Across the app**
- Course search
- Student and instructor dashboards for their own courses
- Uploaded files are removed from storage when their assignment, submission or material is deleted

## Tech stack

| Area | Tools |
|---|---|
| Backend | Python, Django |
| Database | SQLite |
| Frontend | Django templates, Bootstrap, custom CSS |
| Rich text | django-froala-editor |
| Files and images | Pillow, django-cleanup |

## Planning and design documents

The project was planned and designed before it was built. The documents are part of this repository or linked from it.

| Document | Where |
|---|---|
| Functional requirements | [`FunctionalRequirements.docx`](FunctionalRequirements.docx) in this repository |
| Gantt chart | [`Project Gantt Chart.xlsx`](Project%20Gantt%20Chart.xlsx) in this repository, also on [Google Sheets](https://docs.google.com/spreadsheets/d/1DcrNyWu0C5bChdr00rlghfwas8pG24TgNMvCMtA2_tY/edit?gid=0#gid=0) |
| Entity relationship diagram | [Figma board](https://www.figma.com/board/UQNcDgun2TJrc0eVdP9ABQ/ERD--(LEARNING-MANAGEMENT-SYSTEM)?node-id=0-1&t=Ux4GpxGwlumqt3Dj-1) |
| UI/UX design | [Figma file](https://www.figma.com/design/Ckwwg8ZgcVIjSnhG7iSwuW/Klase?node-id=0-1&t=pzWP1kOPiEt2Ndh6-1) |

## Functional requirements

1. **User authentication:** students register with a username, email and password and can log in and out. Instructors are created by an administrator and can log in and out.
2. **Course management:** instructors create, update and delete courses with a title, description and other details.
3. **Enrollment management:** students view available courses, enroll in a course and withdraw from it.
4. **Assignment submission:** students submit assignments in different formats, such as documents or code files. Instructors view and download submissions, grade them and give feedback.
5. **Discussion forum:** students and instructors post and reply in course discussions.

## Data model

The main entities, defined in `main/models.py` and `discussion/models.py`:

- **Student** and **Instructor**, each with a name, email, password, role and profile photo
- **Course**, with a code, title, description, an assigned instructor, and a student key and instructor key
- **Announcement**, **Assignment** and **Material**, each belonging to a course
- **Submission**, linking a student to an assignment with a file, marks and status. A student can submit once per assignment
- **StudentDiscussion** and **InstructorDiscussion**, the messages in a course discussion

## Getting started

### Requirements

- Python 3
- pip

### Run locally

1. Download this repository, then extract `lms.zip` and open the extracted `lms` folder in a terminal.

2. Create and activate a virtual environment.

   Windows:
   ```bash
   python -m venv env
   env\Scripts\activate
   ```

   macOS or Linux:
   ```bash
   python3 -m venv env
   source env/bin/activate
   ```

3. Install the dependencies.
   ```bash
   pip install -r requirements.txt
   ```

4. Create and apply the database migrations.
   ```bash
   python manage.py makemigrations
   python manage.py migrate
   ```

5. Create an administrator account. You need it to add instructors.
   ```bash
   python manage.py createsuperuser
   ```

6. Start the server.
   ```bash
   python manage.py runserver
   ```

The app runs at [http://127.0.0.1:8000/](http://127.0.0.1:8000/) and the admin portal is at [http://127.0.0.1:8000/admin/](http://127.0.0.1:8000/admin/).

### Add an instructor

Instructors cannot register on their own. Log in to the admin portal, open **Instructors** and add one, then log in from the app's login page with that account.

## Project structure

```
lms/
├── manage.py
├── requirements.txt
├── LICENCE
├── klase/             # project settings and root URLs
├── main/              # students, instructors, courses, announcements, assignments, submissions, materials
├── discussion/        # course discussion for students and instructors
├── templates/         # landing, login, registration, dashboard and error pages
├── static/            # Bootstrap, stylesheets and icons
└── media/             # uploaded profile photos, assignments, submissions and materials
```

## Project status

Klase is a course project. It runs with Django's development settings (debug mode on, SQLite, a development secret key), so it is meant for local use and demonstration rather than production deployment.

## Team

Cebu Institute of Technology – University, CSIT327, Group 7, BSIT 3.

| Member | Role in the repository |
|---|---|
| Matthew Rimar S. Martus | Repository owner |
| Earl Owen V. Calzada | Team member |
| Emmanuel A. Cagampang Jr. | Team member |

## License

Released under the MIT License. See the `LICENCE` file in the project folder.
