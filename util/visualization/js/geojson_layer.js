(async()=>{
// @PARAMS@
  const iconStyle = new ol.style.Style({
    geometry: _P.feature.getGeometry().getInteriorPoint(),
    image: new ol.style.Icon({
      src: _P.icon,
      anchor: [0.5, 0.5]
    })
  });
  const styleFunction = function(feature) {
    // Styling
    const map = document.querySelector("terra-map");
    const styles = getComputedStyle(map);
    const token = (name) => styles.getPropertyValue(name).trim();

    const type = feature.getGeometry().getType();
    
    if (type === "Point") {
      return new ol.style.Style({
        text: new ol.style.Text({
          text: _P.event_id,
          fill: new ol.style.Fill({
            color: token("--terra-color-spacesuit-white")
          }),
          stroke: new ol.style.Stroke({
            color: token("--terra-color-spacesuit-white")
          }),
          font: `${token("--terra-font-family--public-sans")}`,
          offsetY: 19
        })
      });
    } else {
      return new ol.style.Style({
        fill: new ol.style.Fill({
          color: _P.color
        }),
        stroke: new ol.style.Stroke({
          color: _P.stroke_color,
          width: _P.stroke_width
        }),
        text: new ol.style.Text({
          text: _P.event_id,
          fill: new ol.style.Fill({
            color: token("--terra-color-spacesuit-white")
          }),
          stroke: new ol.style.Stroke({
            color: token("--terra-color-spacesuit-white")
          }),
          font: `${token("--terra-font-family--public-sans")}`,
          offsetY: 19
        })
      });
    }
  }
  const featureSource = new ol.source.Vector({
    features: [new ol.format.GeoJSON().readFeature(_P.feature, {
        dataProjection: "EPSG:4326",
        featureProjection: "EPSG:3857",
      }
    )]
  });
  return new ol.layer.Vector({
      source: featureSource,
      style: [styleFunction(featureSource.getFeatures()[0]), iconStyle]
  });
})()
