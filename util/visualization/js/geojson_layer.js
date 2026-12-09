(async()=>{
// @PARAMS@
  const styles = {
    'Point': new Style({
      image: image,
    }),
    'Polygon': new Style({
      stroke: new Stroke({
        color: 'blue',
        lineDash: [4],
        width: 3,
      }),
      fill: new Fill({
        color: 'rgba(0, 0, 255, 0.1)',
      }),
    }),
  };
  const icons = {
    "drought": "icon-dust-and-haze.svg",
    "dustHaze": "icon-dust-and-haze.svg",
    "earthquakes": "icon-dust-and-haze.svg",
    "floods": "icon-floods.svg",
    "landslides": "icon-dust-and-haze.svg",
    "manmade": "icon-manmade.svg",
    "seaLakeIce": "icon-sea-and-lake-ice.svg",
    "severeStorms": "icon-severe-storms.svg",
    "snow": "icon-snow.svg",
    "tempExtremes": "icon-wildfires.svg",
    "volcanoes": "icon-volcanoes.svg",
    "waterColor": "icon-water-color.svg",
    "wildfires": "icon-wildfires.svg"
  }
  const ICON_SOURCE = "../assets/natural_events/"
  const styleFunction = function(feature) {
    return styles[feature.getGeometry().getType()];
  };
  const iconFunction = function(category) {
    return ICON_SOURCE + icons[category]
  }
  const geojsonSource = new VectorSource({
    features: new GeoJSON().readFeatures(_P.features)
  })
  feature_layers = []
  for (i = 0; i < geojsonSource.features.length; i++) {
    featureIcon = new Feature({
        geometry: new Point(geojsonSource.features[i])
    })
    featureLayer = new VectorLayer({
        source: geojsonSource.features[i],
        style: styleFunction
    })
  }
})()
