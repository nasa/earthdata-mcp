(async()=>{
// @PARAMS@
  const styleFunction = function(feature) {
    const type = feature.getGeometry().getType();

    if (type === "Point") {
      return new ol.style.Style({
        image: new ol.style.Icon({
          src: _P.icon
        }),
        text: new ol.style.Text({
          text: _P.event_id
        })
      });
    } else {
      return new ol.style.Style({
        fill: _P.color,
        stroke: new ol.style.Stroke({
          color: _P.stroke_color,
          width: _P.stroke_width
        }),
        text: new ol.style.Text({
          text: _P.event_id
        })
      });
    }
  }
  const featureSource = new ol.source.Vector.VectorSource({
    features: [new ol.format.GeoJSON().readFeature(_P.feature, {
        dataProjection: "EPSG:4326",
        featureProjection: "EPSG:3857",
      }
    )]
  });
  return new ol.layer.Vector.VectorLayer({
      source: featureSource,
      style: styleFunction(featureSource.getFeatures())
  });
})()
