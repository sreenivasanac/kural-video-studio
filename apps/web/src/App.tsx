import { Navigate, Route, Routes } from 'react-router-dom';
import { LandingPage } from './routes/LandingPage';
import { LoginPage } from './routes/LoginPage';
import { StudioPage } from './routes/studio/StudioPage';
import { StatesReviewPage } from './routes/StatesReviewPage';

export function App() {
  return (
    <Routes>
      <Route path="/" element={<LandingPage />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/app" element={<StudioPage />} />
      <Route path="/states" element={<StatesReviewPage />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
