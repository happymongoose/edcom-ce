import React, { Component } from 'react';
import axios from 'axios';
import { Link } from 'react-router-dom';

export default class BackupHealthNotice extends Component {
  state = { health: null };

  componentDidMount() {
    this.active = true;
    this.load();
    this.timer = setInterval(()=>{if(document.visibilityState!=='hidden')this.load();}, 5 * 60 * 1000);
  }

  componentWillUnmount() {
    this.active = false;
    clearInterval(this.timer);
  }

  load = () => {
    axios.get('/api/admin/backup-health?disablenotify=true').then(response => {
      if (this.active) this.setState({ health: response.data });
    }).catch(() => {
      if (this.active) this.setState({ health: { configured: true, level: 'warning',
        message: 'Backup health could not be checked. Check the server backup status.' } });
    });
  }

  render() {
    const health = this.state.health;
    if (!health || !health.configured || health.level === 'success') return null;
    const level = health.level === 'danger' ? 'danger' : 'warning';
    return <div className={'alert alert-' + level} role="alert" style={{ margin: '12px 20px' }}>
      <strong>Backups: </strong>{health.message}
      {health.last_verified_at && <span> Last verified: {new Date(health.last_verified_at).toLocaleString()}.</span>}
      {' '}<Link to="/backups">View backups</Link>
    </div>;
  }
}
