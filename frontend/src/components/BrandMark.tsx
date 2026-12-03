import {Box} from '@mantine/core';
import {initials, type BrandTheme} from '../theme/brand';

/** The company logo, a separate dark-mode logo when one is set, or the company's initials. */
export function BrandLogo({theme, height = 28}: {theme: BrandTheme; height?: number}) {
  if (!theme.logo) {
    return (
      <span className="brand-monogram" style={{height, minWidth: height, fontSize: height * 0.42}} aria-label={theme.name}>
        {initials(theme.name)}
      </span>
    );
  }
  if (theme.logo_dark) {
    return (
      <>
        <Box component="img" src={theme.logo} alt={theme.name} className="brand-logo" style={{height}} darkHidden />
        <Box component="img" src={theme.logo_dark} alt={theme.name} className="brand-logo" style={{height}} lightHidden />
      </>
    );
  }
  return <img src={theme.logo} alt={theme.name} className="brand-logo" style={{height}} />;
}

/** "Powered by <partner>" pill for the header. Nothing when the theme has no partner. */
export function PoweredBy({theme}: {theme: BrandTheme}) {
  const partner = theme.powered_by;
  if (!partner) return null;
  return (
    <div className="powered-by-cloudera" title={`Powered by ${partner.name}`}>
      <span className="powered-by-label">Powered by</span>
      {partner.logo ? <img src={partner.logo} alt={partner.name} className="cloudera-logo" /> : <span className="powered-by-name">{partner.name}</span>}
    </div>
  );
}
