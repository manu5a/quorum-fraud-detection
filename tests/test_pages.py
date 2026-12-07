import pytest

PAGES = {
    "/": "Dashboard",
    "/live": "Live scoring",
    "/history": "Transaction history",
    "/history/1": "Quorum",
    "/fraud-alerts": "Fraud alerts",
    "/model": "Model",
}


@pytest.mark.parametrize("path,title", PAGES.items())
def test_each_page_loads(client, path, title):
    r = client.get(path)
    assert r.status_code == 200 and r.mimetype == "text/html"
    assert title.encode() in r.data and b"/static/app.js" in r.data


@pytest.mark.parametrize("path", ["/static/app.js", "/static/style.css"])
def test_static_files_are_served(client, path):
    assert client.get(path).status_code == 200


def test_the_footer_credit_is_in_the_shared_script(client):
    assert b"Developed by Manoj" in client.get("/static/app.js").data
