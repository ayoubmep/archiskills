# CityKit - HTTP + image decoding through .NET (works inside Revit on any Python engine)
import clr

try:
    clr.AddReference('System')
except Exception:
    pass
from System.Net import WebRequest, ServicePointManager, SecurityProtocolType, DecompressionMethods  # noqa: E402
from System.IO import MemoryStream, File  # noqa: E402
from System.Text import Encoding  # noqa: E402
from System import Uri  # noqa: E402

UA = 'CityKit/1.3 (Revit city modeling toolkit; +https://github.com/ayoubmep/archiskills)'

try:
    ServicePointManager.SecurityProtocol = ServicePointManager.SecurityProtocol | SecurityProtocolType.Tls12
except Exception:
    pass


class HttpError(Exception):
    pass


def _req(url, timeout, method='GET', body=None, ctype=None, accept=None):
    r = WebRequest.Create(url)
    r.Timeout = int(timeout * 1000)
    r.ReadWriteTimeout = int(timeout * 1000)
    try:
        r.UserAgent = UA
    except Exception:
        r.Headers.Add('User-Agent', UA)
    try:
        r.AutomaticDecompression = DecompressionMethods.GZip | DecompressionMethods.Deflate
    except Exception:
        pass
    if accept:
        try:
            r.Accept = accept
        except Exception:
            pass
    r.Method = method
    if body is not None:
        data = Encoding.UTF8.GetBytes(body)
        r.ContentType = ctype or 'application/x-www-form-urlencoded'
        r.ContentLength = data.Length
        s = r.GetRequestStream()
        s.Write(data, 0, data.Length)
        s.Close()
    try:
        resp = r.GetResponse()
    except Exception as e:
        msg = str(e)
        raise HttpError(msg[:200])
    st = resp.GetResponseStream()
    ms = MemoryStream()
    st.CopyTo(ms)
    st.Close()
    resp.Close()
    return ms.ToArray()


def get_bytes(url, timeout=25):
    return _req(url, timeout)


def get_text(url, timeout=25):
    return Encoding.UTF8.GetString(_req(url, timeout))


def post_text(url, body, timeout=60):
    return Encoding.UTF8.GetString(_req(url, timeout, 'POST', body))


def urlenc(s):
    return Uri.EscapeDataString(s)


def write_text(path, txt):
    from System.Text import UTF8Encoding
    File.WriteAllText(path, txt, UTF8Encoding(False))


def read_text(path):
    return File.ReadAllText(path, Encoding.UTF8)


def save_bytes(path, data):
    File.WriteAllBytes(path, data)


def read_bytes(path):
    return File.ReadAllBytes(path)


def decode_png_bgra(path_or_bytes):
    """Returns (w, h, BGRA byte array) using WPF (present in every Revit)."""
    clr.AddReference('PresentationCore')
    clr.AddReference('WindowsBase')
    from System.Windows.Media.Imaging import PngBitmapDecoder, BitmapCreateOptions, BitmapCacheOption, \
        FormatConvertedBitmap
    from System.Windows.Media import PixelFormats
    from System import Array, Byte
    data = path_or_bytes
    if isinstance(path_or_bytes, str):
        data = File.ReadAllBytes(path_or_bytes)
    dec = PngBitmapDecoder(MemoryStream(data), BitmapCreateOptions.PreservePixelFormat, BitmapCacheOption.OnLoad)
    fr = FormatConvertedBitmap(dec.Frames[0], PixelFormats.Bgra32, None, 0)
    w, h = fr.PixelWidth, fr.PixelHeight
    buf = Array.CreateInstance(Byte, w * h * 4)
    fr.CopyPixels(buf, w * 4, 0)
    return w, h, buf


def osm_xml_to_elements(xml_text, want=None):
    """Convert OSM API XML into Overpass-like 'out geom' elements (nodes + ways with geometry)."""
    from .compat import san
    clr.AddReference('System.Xml')
    from System.Xml import XmlDocument
    doc = XmlDocument()
    doc.LoadXml(xml_text)
    nodes = {}
    els = []
    for n in doc.SelectNodes('/osm/node'):
        nid = n.GetAttribute('id')
        lat = float(n.GetAttribute('lat'))
        lon = float(n.GetAttribute('lon'))
        nodes[nid] = (lat, lon)
        tags = {}
        for t in n.SelectNodes('tag'):
            tags[t.GetAttribute('k')] = t.GetAttribute('v')
        if tags:
            els.append({'type': 'node', 'id': int(nid), 'lat': lat, 'lon': lon, 'tags': san(tags)})
    for w in doc.SelectNodes('/osm/way'):
        tags = {}
        for t in w.SelectNodes('tag'):
            tags[t.GetAttribute('k')] = t.GetAttribute('v')
        if not tags:
            continue
        geom = []
        for nd in w.SelectNodes('nd'):
            ll = nodes.get(nd.GetAttribute('ref'))
            if ll:
                geom.append({'lat': ll[0], 'lon': ll[1]})
        if len(geom) >= 2:
            els.append({'type': 'way', 'id': int(w.GetAttribute('id')), 'tags': san(tags), 'geometry': geom})
    return els
