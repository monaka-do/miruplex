// Only included in the isolated test copy. All ordinary checks run first.
fn isolated_owner(doc: &Input, pages: &Projection, path: &str, id: u64) -> Option<usize> {
    let pages = pages.as_ref().ok()?;
    let mut refs = doc.links.iter().flat_map(|(owner, links)| {
        links.values().filter(move |link| link.path == path).map(move |_| owner)
    });
    let owner = refs.next()?;
    if refs.next().is_some() { return None; }
    let slide = doc.root(owner).ok()?;
    if slide.name != "p:sld" || deck::background_reference(slide).ok()?.is_some() {
        return None;
    }
    let tree = slide.one("p:cSld").ok()?.one("p:spTree").ok()?;
    let pic = tree.one("p:pic").ok()?;
    let embed = pic.one("p:blipFill").ok()?.one("a:blip").ok()?.get("r:embed").ok()?;
    if doc.resolve(owner, embed, "image").ok()? != path { return None; }
    let mut owners = pages.iter().enumerate().filter(|(_, p)| p.part == slide.part);
    let (index, page) = owners.next()?;
    if owners.next().is_some() || page.hidden || page.size.is_none()
        || pages.iter().any(|p| p.hidden)
        || !page.items.iter().any(|i| i.image == Some(id))
        || pages.iter().flat_map(|p| &p.items).filter(|i| i.image == Some(id)).count() != 1
    {
        return None;
    }
    Some(index + 1)
}
