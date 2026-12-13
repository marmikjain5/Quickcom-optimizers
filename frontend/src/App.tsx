import React from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { HomePage } from "./pages/HomePage";
import { PredictionsDashboardPage } from "./features/predictions/pages/PredictionsDashboardPage";
import { CustomerRemindersPage } from "./features/predictions/pages/CustomerRemindersPage";
import { OperationsDashboardPage } from "./features/delivery/pages/OperationsDashboardPage";
import { OrderBatchingPage } from "./features/order-batching/OrderBatchingPage";
import { PhotoVerificationPage } from "./features/photo-verification/PhotoVerificationPage";
import { AddressIntelligencePage } from "./features/address-intelligence/AddressIntelligencePage";
import { SimulationPage } from "./features/predictions/pages/SimulationPage";

export const App: React.FC = () => <BrowserRouter><Routes><Route path="/" element={<Layout />}>
  <Route index element={<HomePage />} />
  <Route path="simulation" element={<SimulationPage />} />
  <Route path="batching" element={<OrderBatchingPage />} />
  <Route path="predictions" element={<PredictionsDashboardPage />} />
  <Route path="predictions/reminders" element={<CustomerRemindersPage />} />
  <Route path="photos" element={<PhotoVerificationPage />} />
  <Route path="addresses" element={<AddressIntelligencePage />} />
  <Route path="operations" element={<OperationsDashboardPage />} />
</Route></Routes></BrowserRouter>;
export default App;
