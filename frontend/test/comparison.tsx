import { render } from '@testing-library/react';
import { ComparePage } from '../src/Compare';
import { useRoute } from '../src/api';
import type { Campaign } from '../src/types';

function RoutedComparison({ campaigns }: Readonly<{ campaigns: Campaign[] }>) {
  return <ComparePage campaigns={campaigns} params={useRoute().params} />;
}

export function renderComparison(campaigns: Campaign[], query = new URLSearchParams({ id: campaigns[0].campaign_id }).toString()) {
  window.history.replaceState(null, '', `#compare?${query}`);
  const result = render(<RoutedComparison campaigns={campaigns} />);
  return { ...result, updateCampaigns: (rows: Campaign[]) => result.rerender(<RoutedComparison campaigns={rows} />) };
}
