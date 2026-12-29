import { render, screen } from '@testing-library/react';
import StockPredictionCard from './StockPredictionCard';

test.each([
    [100, 105, '+5.00%'],
    [100, 95, '-5.00%'],
    [100, 100, '0.00%'],
    [0, 105, 'Unavailable'],
])('MM-19 shows a projected change from %s to %s', (recentClose, recentPredicted, label) => {
    render(<StockPredictionCard data={{
        companyName: 'Example', symbol: 'TEST', recentClose, recentPredicted,
        predictions: [{ date: '2025-01-03', predictedClose: recentPredicted }],
    }} />);
    expect(screen.getByText(/Projected next-session change/i)).toHaveTextContent(label);
    expect(screen.queryByText(/prediction error|accuracy/i)).toBeNull();
});
