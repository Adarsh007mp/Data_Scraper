## Find My Hostel - Data Scraper

Minimal full-stack app to scrape hostel and paying guest data from Google Maps using the Places API, store it in MongoDB, and download newly collected data as CSV.

### Backend (FastAPI)

- **Location**: `backend/`
- **Main entry**: `main.py`
- **Install dependencies**:

```bash
cd backend
pip install -r requirements.txt
```

- **Environment variables**: create a `.env` file in `backend/` (you can copy from `.env.example`):

```bash
cp .env.example .env  # on Windows PowerShell: copy .env.example .env
```

`backend/.env`:

```bash
GOOGLE_PLACES_API_KEY=YOUR_GOOGLE_PLACES_API_KEY
MONGODB_URI=mongodb+srv://helloworkspace123_db_user:a7uQIcWhqbE1tM9G@cluster0.3edt15p.mongodb.net/
MONGODB_DB_NAME=hostel_scraper
MONGODB_COLLECTION_NAME=places
```

- **Run backend**:

```bash
uvicorn main:app --reload --port 8000
```

The API will be available at `http://localhost:8000`, with the main endpoint:

- `POST /scrape` – body: `{ "location": "Koramangala, Bangalore" }`

### Frontend (React + Vite)

- **Location**: `frontend/`
- **Main entry**: `src/main.jsx`, main app: `src/App.jsx`
- **Install dependencies**:

```bash
cd frontend
npm install
```

- **Environment variables**: create `frontend/.env` to override the backend URL if needed (optional):

```bash
VITE_API_BASE_URL=http://localhost:8000
```

- **Run frontend dev server**:

```bash
npm run dev
```

By default Vite serves the app on `http://localhost:5173`.

### Docker Compose (full stack)

Runs **MongoDB**, the **FastAPI backend**, and a **production-built frontend** (nginx on port 5173).

1. Create `backend/.env` from `backend/.env.example` and set at least `GOOGLE_PLACES_API_KEY`.
2. From the project root:

```bash
docker compose up --build
```

3. Open the app at `http://localhost:5173` (API: `http://localhost:8000`, MongoDB: `localhost:27017`).

The compose file points the API at the local `mongo` service (`mongodb://mongo:27017/`). To use **MongoDB Atlas** instead, set `MONGODB_URI` in `backend/.env` and remove or override the `MONGODB_URI` entry under `backend.environment` in `docker-compose.yml`.

For **Google Sheets**, place `service_account.json` in `backend/` and run:

```bash
docker compose -f docker-compose.yml -f docker-compose.sheets.yml up --build
```

See `.env.docker.example` for optional root-level variables (e.g. `VITE_API_BASE_URL`).

### Usage flow

1. Start MongoDB Atlas using the provided connection string (or use Docker Compose with the included `mongo` service).
2. Start the backend (FastAPI) on port 8000.
3. Start the frontend (Vite) on port 5173.
4. Open `http://localhost:5173` in your browser.
5. Enter a location (city/area) and click **Submit**.
6. Wait for the loading overlay to disappear and for the **Data scraped successfully** message.
7. View the scraped data in the table and click **Download CSV** to save it locally.

