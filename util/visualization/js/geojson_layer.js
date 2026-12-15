(async()=>{
// @PARAMS@
  const featureSource = new ol.source.Vector({
    features: [new ol.format.GeoJSON().readFeature(_P.feature, {
        dataProjection: "EPSG:4326",
        featureProjection: "EPSG:3857",
      }
    )]
  });
  let iconStyle;
  if (featureSource.getFeatures()[0].getGeometry().getType() === "Point") {
    iconStyle = new ol.style.Style({
      geometry: featureSource.getFeatures()[0].getGeometry(),
      image: new ol.style.Icon({
        src: _P.icon,
        anchor: [0.5, 0.5]
      })
    });
  } else if (featureSource.getFeatures()[0].getGeometry().getType() === "Polygon") {
    iconStyle = new ol.style.Style({
      geometry: featureSource.getFeatures()[0].getGeometry().getInteriorPoint(),
      image: new ol.style.Icon({
        src: _P.icon,
        anchor: [0.5, 0.5]
      })
    });
  } else {
    iconStyle = new ol.style.Style({
      geometry: new ol.geom.Point(featureSource.getFeatures()[0].getGeometry().getCoordinateAt(1)),
      image: new ol.style.Icon({
        src: _P.icon,
        anchor: [0.5, 0.5]
      })
    });
  }
  const styleFunction = function(feature) {
    // Styling
    const map = document.querySelector("terra-map");
    const styles = getComputedStyle(map);
    const token = (name) => styles.getPropertyValue(name).trim();

    const type = feature.getGeometry().getType();

    const fontSize = `${token("--terra-font-size-large")}`
    const fontFamily = `${token("--terra-font-family--public-sans")}`
    const fontFill = `${token("--terra-color-spacesuit-white")}`
    const fontStroke = `${token("-terra-color-carbon-black")}`
    
    if (type === "Point") {
      return new ol.style.Style({
        text: new ol.style.Text({
          text: _P.event_id,
          fill: new ol.style.Fill({
            color: fontFill
          }),
          stroke: new ol.style.Stroke({
            color: fontStroke,
            width: 1.0
          }),
          font: `${fontSize} ${fontFamily}`,
          offsetY: 23
        })
      });
    } else if (type === "Polygon") {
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
            color: fontFill
          }),
          stroke: new ol.style.Stroke({
            color: fontStroke,
            width: 1.0
          }),
          font: `${fontSize} ${fontFamily}`,
          offsetY: 23
        })
      });
    } else {
      return new ol.style.Style({
        stroke: new ol.style.Stroke({
          color: _P.stroke_color,
          width: _P.stroke_width
        }),
        text: new ol.style.Text({
          text: _P.event_id,
          fill: new ol.style.Fill({
            color: fontFill
          }),
          stroke: new ol.style.Stroke({
            color: fontStroke,
            width: 1.0
          }),
          font: `${fontSize} ${fontFamily}`,
          offsetY: 23
        })
      });
    }
  }
  let featureStyle = [styleFunction(featureSource.getFeatures()[0]), iconStyle];
  if (iconStyle === null) {
    featureStyle = [styleFunction(featureSource.getFeatures()[0])]
  }
  return new ol.layer.Vector({
      source: featureSource,
      style: featureStyle
  });
})()
