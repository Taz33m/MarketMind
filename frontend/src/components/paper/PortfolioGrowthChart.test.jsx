import { fireEvent, render, screen } from '@testing-library/react';
import { apiRequest } from '../../config/api';
import PortfolioGrowthChart from './PortfolioGrowthChart';

// chart.js / react-chartjs-2 don't render meaningfully in jsdom; stub them
// (matches the existing PaperTradingPage test).
vi.mock('react-chartjs-2', () => ({ Line: ({ data }) => <div data-testid="line-chart">{data.datasets[0].data.join(",")}</div> }));
vi.mock('chart.js', () => ({
    Chart: { register: vi.fn() },
    CategoryScale: {},
    LinearScale: {},
    PointElement: {},
    LineElement: {},
    Title: {},
    Tooltip: {},
    Legend: {},
    Filler: {},
}));
vi.mock('../../config/api', async () => ({
    ...(await vi.importActual('../../config/api')),
    apiRequest: vi.fn(),
}));

describe('PortfolioGrowthChart', () => {
    test('renders the performance panel and chart once history loads', async () => {
        apiRequest.mockResolvedValue({
            dates: ['2024-01-01', '2024-01-02', '2024-01-03'],
            values: [100000, 105000, 110000],
        });
        render(<PortfolioGrowthChart totalValue={110000} />);

        expect(await screen.findByText('Portfolio Performance')).toBeInTheDocument();
        expect(await screen.findByTestId('line-chart')).toBeInTheDocument();
        expect(screen.getByRole('button', { name: '1M' })).toBeInTheDocument();
    });

    test('MM-14 preserves a real two-point 1D history', async () => {
        apiRequest.mockResolvedValueOnce({ dates: [], values: [] }).mockResolvedValueOnce({
            dates: ['2025-04-01', '2025-04-02'], values: [100000, 100200],
        });
        render(<PortfolioGrowthChart totalValue={100200} />);
        expect(await screen.findByText('No trades in this period.')).toBeInTheDocument();
        fireEvent.click(screen.getByRole('button', { name: '1D' }));
        expect(await screen.findByTestId('line-chart')).toHaveTextContent('100000,100200');
        expect(apiRequest).toHaveBeenLastCalledWith(expect.stringContaining('period=1d'));
    });

    test('MM-14 reports an unavailable history without generating prices', async () => {
        apiRequest.mockRejectedValue(new Error('backend down'));
        render(<PortfolioGrowthChart totalValue={110000} />);
        expect(await screen.findByText('Portfolio history is unavailable.')).toBeInTheDocument();
        expect(screen.queryByTestId('line-chart')).toBeNull();
    });
});
