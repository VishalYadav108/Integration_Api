import { useState, useEffect } from 'react';
import { Box, Button, CircularProgress } from '@mui/material';
import axios from 'axios';

export const HubSpotIntegration = ({ user, org, integrationParams, setIntegrationParams }) => {
  const [connected, setConnected] = useState(false);
  const [connecting, setConnecting] = useState(false);

  // Trigger HubSpot OAuth popup
  const initiateHubSpotConnection = async () => {
    try {
      setConnecting(true);

      const payload = new FormData();
      payload.append('user_id', user);
      payload.append('org_id', org);

      const response = await axios.post(
        'http://localhost:8000/integrations/hubspot/authorize',
        payload
      );
      const authorizationURL = response?.data;

      const popupWindow = window.open(
        authorizationURL,
        'HubSpot Authorization',
        'width=600,height=700'
      );

      const popupChecker = window.setInterval(() => {
        if (popupWindow?.closed !== false) {
          window.clearInterval(popupChecker);
          finalizeHubSpotConnection();
        }
      }, 250);
    } catch (error) {
      setConnecting(false);
      alert(error?.response?.data?.detail || 'Authorization failed');
    }
  };

  // Retrieve credentials after popup closes
  const finalizeHubSpotConnection = async () => {
    try {
      const payload = new FormData();
      payload.append('user_id', user);
      payload.append('org_id', org);

      const response = await axios.post(
        'http://localhost:8000/integrations/hubspot/credentials',
        payload
      );
      const credentials = response.data;

      if (credentials) {
        setConnected(true);
        setIntegrationParams(prev => ({ ...prev, credentials, type: 'HubSpot' }));
      }

      setConnecting(false);
    } catch (error) {
      setConnecting(false);
      alert(error?.response?.data?.detail || 'Failed to obtain credentials');
    }
  };

  // Check initial integration state
  useEffect(() => {
    const isAlreadyConnected =
      integrationParams?.credentials && integrationParams?.type === 'HubSpot';
    setConnected(!!isAlreadyConnected);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <Box sx={{ mt: 2 }}>
      HubSpot Parameters
      <Box display="flex" justifyContent="center" alignItems="center" sx={{ mt: 2 }}>
        <Button
          variant="contained"
          onClick={connected ? undefined : initiateHubSpotConnection}
          color={connected ? 'success' : 'primary'}
          disabled={connecting}
          sx={{
            pointerEvents: connected ? 'none' : 'auto',
            cursor: connected ? 'default' : 'pointer',
            opacity: connected ? 1 : undefined
          }}
        >
          {connected
            ? 'HubSpot Connected'
            : connecting
            ? <CircularProgress size={20} />
            : 'Connect to HubSpot'}
        </Button>
      </Box>
    </Box>
  );
};

export default HubSpotIntegration;
