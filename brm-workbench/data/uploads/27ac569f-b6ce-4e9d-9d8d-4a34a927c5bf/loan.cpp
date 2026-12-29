bool approveLoan(int creditScore, double annualIncome) {
    if (creditScore >= 700 && annualIncome > 50000) {
        return true;
    }
    return false;
}
