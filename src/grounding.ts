export const evidence = {
  wrongPinRate: 0.25,
  landmarkRate: 0.8,
  structuredRate: 0.3,
  gpsWithin50m: 0.5,
  unlocatableRate: 0.28,
  assistRecoveryAssumption: 0.6,
};

export function addressImpact(enabled: boolean) {
  const baselineRisk = evidence.wrongPinRate * evidence.unlocatableRate;
  const remainingRisk = enabled ? baselineRisk * (1 - evidence.assistRecoveryAssumption) : baselineRisk;
  return { baselineRisk, remainingRisk, recovered: baselineRisk - remainingRisk };
}
