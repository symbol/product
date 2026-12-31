import styles from './PageLoadingLogo.module.scss';
import CustomImage from '@/app/components/CustomImage';
import { createAssetURL } from '@/app/utils/client';

/**
 * Renders the animated logo during page navigation.
 * @param {object} props - component props.
 * @param {string} props.className - shared loading logo styles.
 * @returns {JSX.Element} the loading logo.
 */
export const PageLoadingLogo = ({ className }) => (
	<CustomImage className={`${styles.animatedLogo} ${className}`} src={createAssetURL('/images/logo.png')} alt="" />
);
