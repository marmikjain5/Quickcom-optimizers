import React from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { HomePage } from "./pages/HomePage";
import { PredictionsDashboardPage } from "./features/predictions/pages/PredictionsDashboardPage";
import { CustomerRemindersPage } from "./features/predictions/pages/CustomerRemindersPage";
import { OperationsDashboardPage } from "./features/delivery/pages/OperationsDashboardPage";
import { OrderBatchingPage } from "./features/order-batching/OrderBatchingPage";
import PhotoWorkflow from "../../src/PhotoWorkflow";
import { AddressIntelligencePage } from "./pages/AddressIntelligencePage";

export const App: React.FC = () => {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Layout />}>
          <Route index element={<HomePage />} />
          <Route path="batching" element={<OrderBatchingPage />} />
          <Route path="predictions" element={<PredictionsDashboardPage />} />
          <Route path="predictions/reminders" element={<CustomerRemindersPage />} />
          <Route path="operations" element={<OperationsDashboardPage />} />
          <Route path="photo-verification" element={<PhotoWorkflow />} />
          <Route path="address-intelligence" element={<AddressIntelligencePage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
};

export default App;
