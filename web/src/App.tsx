import {ShipListScreen} from './screens/ShipListScreen';
import {ShipScreen} from './screens/ShipScreen';
import {ships} from './ships';
import {useHashRoute} from './useHashRoute';

export const App = () => {
  const {shipId, categories = []} = useHashRoute();
  const ship = ships.find(s => s.id === shipId);

  return ship ? <ShipScreen key={ship.id} summary={ship} categories={categories} /> : <ShipListScreen />;
};
