import { API_BASE_URL } from '../config/api';

const API_URL = `${API_BASE_URL}/api`;

function getHeaders() {
  const token = localStorage.getItem('token') || localStorage.getItem('access_token') || '';
  return {
    'Content-Type': 'application/json',
    Authorization: `Bearer ${token}`
  };
}

// A failed request throws with the server's message instead of resolving to an error body.
async function readJson(response: Response, fallback: string) {
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = body && typeof body.detail === 'string' ? body.detail : '';
    throw new Error(detail || `${fallback} (HTTP ${response.status})`);
  }
  return body;
}

export interface DatabaseConfig {
  db_name?: string;
  name?: string;
  db_type: 'postgresql' | 'mysql' | 'sqlite' | 'mongodb' | string;
  host?: string;
  port?: number;
  username?: string;
  password?: string;
  database?: string;
  connection_string?: string;
  description?: string;
}

export const databaseConnectionsAPI = {

  // Get all connections for the user
  async listConnections() {
    const response = await fetch(`${API_URL}/connections/list`, {
      headers: getHeaders()
    });
    return readJson(response, 'Could not load connections');
  },

  // Get a specific connection
  async getConnection(connectionId: string | number) {
    const response = await fetch(`${API_URL}/connections/${connectionId}`, {
      headers: getHeaders()
    });
    return response.json();
  },

  // Get tables for a connection
  async getTables(connectionId: string | number) {
    const response = await fetch(`${API_URL}/connections/${connectionId}/tables`, {
      method: 'POST',
      headers: getHeaders()
    });
    return response.json();
  },

  // Delete a connection
  async deleteConnection(connectionId: string | number) {
    const response = await fetch(`${API_URL}/connections/${connectionId}`, {
      method: 'DELETE',
      headers: getHeaders()
    });
    return readJson(response, 'Could not delete the connection');
  },

  // Retest a connection
  async retestConnection(connectionId: string | number) {
    const response = await fetch(`${API_URL}/connections/${connectionId}/retest`, {
      method: 'POST',
      headers: getHeaders()
    });
    return response.json();
  }
};

export default databaseConnectionsAPI;
