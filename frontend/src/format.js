const whole = new Intl.NumberFormat('en-IN', {
  style: 'currency', currency: 'INR', maximumFractionDigits: 0,
})
const paise = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' })
export const inr = (v) => (Number.isInteger(v) ? whole : paise).format(v)
export const inrRound = (v) => whole.format(Math.round(v))
export const num = (v) => v.toLocaleString('en-IN')
export const pct = (v, digits = 0) => `${(v * 100).toFixed(digits)}%`

const IST = { timeZone: 'Asia/Kolkata' }
const dayFmt = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', ...IST })
const longFmt = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric', ...IST })
const timeFmt = new Intl.DateTimeFormat('en-IN', {
  day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', ...IST,
})
// date-only strings are pinned to noon IST so no viewer timezone shifts the day
const at = (s) => new Date(s.length === 10 ? `${s}T12:00:00+05:30` : s)
export const day = (s) => dayFmt.format(at(s))
export const longDay = (s) => longFmt.format(at(s))
export const dateTime = (s) => timeFmt.format(at(s))
export const daysFromToday = (s) => {
  const today = new Intl.DateTimeFormat('en-CA', IST).format(new Date())
  return Math.round((at(s) - at(today)) / 86400000)
}

export const PLAN = {
  pay_in_15_days: 'Pay in 15 days',
  pay_in_3: 'Pay in 3',
  emi_3_months: '3-month EMI',
}
export const DECLINE = {
  score: 'Score below cutoff',
  overdue: 'Overdue repayment',
  device: 'Device risk too high',
  limit: 'Over available limit',
  income: 'Too large for income',
}
export const FEATURE = {
  RevolvingUtilizationOfUnsecuredLines: 'Credit utilization',
  age: 'Age',
  'NumberOfTime30-59DaysPastDueNotWorse': '30–59 days late',
  DebtRatio: 'Debt ratio',
  MonthlyIncome: 'Monthly income',
  NumberOfOpenCreditLinesAndLoans: 'Open credit lines',
  NumberOfTimes90DaysLate: '90+ days late',
  NumberRealEstateLoansOrLines: 'Property loans',
  'NumberOfTime60-89DaysPastDueNotWorse': '60–89 days late',
  NumberOfDependents: 'Dependents',
  IncomeMissing: 'Income missing',
  TotalPastDue: 'Total late payments',
  HasPastDue: 'Any late payment',
  LogIncome: 'Income (log)',
  IncomePerDependent: 'Income per dependent',
  CreditLinesPerAge: 'Credit lines per year of age',
  MonthlyDebt: 'Monthly debt',
}
export const MODEL = {
  gradient_boosting: 'Gradient boosting',
  logistic_regression: 'Logistic regression',
}
