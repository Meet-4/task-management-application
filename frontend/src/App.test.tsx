import { render, screen } from '@testing-library/react';

import { App } from './App';

describe('App', () => {
  it('renders the frontend foundation status', () => {
    render(<App />);

    expect(
      screen.getByRole('heading', {
        level: 1,
        name: /make every task feel clear and achievable/i,
      }),
    ).toBeInTheDocument();
    expect(screen.getByText('Foundation ready')).toBeInTheDocument();
  });
});
