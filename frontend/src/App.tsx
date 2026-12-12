import React from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { HomePage } from "./pages/HomePage";
import { PredictionsDashboardPage } from "./features/predictions/pages/PredictionsDashboardPage";
import { CustomerRemindersPage } from "./features/predictions/pages/CustomerRemindersPage";
import { OperationsDashboardPage } from "./features/delivery/pages/OperationsDashboardPage";

export const App: React.FC = () => {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Layout />}>
          <Route index element={<HomePage />} />
          <Route path="predictions" element={<PredictionsDashboardPage />} />
          <Route path="predictions/reminders" element={<CustomerRemindersPage />} />
          <Route path="operations" element={<OperationsDashboardPage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
};

export default App;
