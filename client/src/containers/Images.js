import React, { Component } from 'react';
import ImageLibrary from '../components/ImageLibrary';
export default class Images extends Component {
  render() {
    return <div className="ed-page"><div className="ed-page-heading"><div><h1>Images</h1><p>Organise and reuse your images. Existing email URLs stay intact.</p></div></div><ImageLibrary {...this.props} standalone /></div>;
  }
}
